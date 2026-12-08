/* VS Code LSP klijent. Server održava dokumente, prijavljuje greške i daje
 * predloge. Ekstenzija dodatno prikazuje HTML iz istog servera u panelu desno.
 */
const vscode = require('vscode');
const fs = require('node:fs');
const path = require('node:path');
const { LanguageClient } = require('vscode-languageclient/node');
const snippets = Object.values(require('./snippets.json'));

let client;

// Jedan jezički klijent pokreće jedan stalni Python LSP proces za radni folder.
async function activate(context) {
    const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    const config = vscode.workspace.getConfiguration('budgetdsl');
    const localPython = folder && path.join(folder, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
    const python = config.get('pythonPath') || (localPython && fs.existsSync(localPython) ? localPython : 'python');
    client = new LanguageClient('budgetdsl', 'Budget DSL LSP', {
        command: python, args: ['-m', 'budgetdsl.lsp'], options: { cwd: folder }
    }, {
        documentSelector: [{ language: 'budgetdsl', scheme: 'file' }, { language: 'budgetdsl', scheme: 'untitled' }],
        initializationOptions: { snippets: Object.fromEntries(snippets.map(value => [value.prefix, value.body])) }
    });
    await client.start();

    let panel;
    let previewDocument;
    let timer;
    let requestId = 0;

    // Poruke su tekst; HTML znakove pretvaramo da ih webview ne izvršava kao kod.
    function showMessage(message) {
        const escaped = message.replace(/[&<>"']/g, char => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        })[char]);
        panel.webview.html = `<html><body><pre style="white-space:pre-wrap">${escaped}</pre></body></html>`;
    }

    // Pregled je dodatni LSP zahtev, posle 400 ms pauze. Tekst server već dobija
    // standardnim didOpen/didChange porukama, uključujući nesačuvane izmene.
    function refreshPreview() {
        clearTimeout(timer);
        const id = ++requestId;
        if (!panel || !previewDocument) return;
        timer = setTimeout(async () => {
            const document = previewDocument;
            const version = document.version;
            const settings = vscode.workspace.getConfiguration('budgetdsl', document.uri);
            try {
                const result = await client.sendRequest('budgetdsl/preview', {
                    uri: document.uri.toString(), months: settings.get('months'), startDate: settings.get('startDate')
                });
                // Zakasneli odgovor ne sme prepisati rezultat novijeg teksta/podešavanja.
                if (!panel || id !== requestId || version !== document.version) return;
                if (result.html) panel.webview.html = result.html;
                else showMessage('Ispravi greške da bi se prikazao rezultat.\n\n' + result.diagnostics.map(item => item.message).join('\n\n'));
            } catch (error) {
                if (panel && id === requestId) showMessage(error.message);
            }
        }, 400);
    }

    context.subscriptions.push(
        // Greške i predloge automatski prikazuje LanguageClient; ovde ih ne registrujemo ponovo.
        vscode.workspace.onDidChangeTextDocument(event => {
            if (event.document === previewDocument) refreshPreview();
        }),
        vscode.workspace.onDidChangeConfiguration(event => {
            if (event.affectsConfiguration('budgetdsl')) refreshPreview();
        }),
        vscode.workspace.onDidCloseTextDocument(document => {
            if (document === previewDocument) panel?.dispose();
        }),
        vscode.commands.registerCommand('budgetdsl.preview', () => {
            const document = vscode.window.activeTextEditor?.document;
            if (document?.languageId !== 'budgetdsl') return;
            previewDocument = document;
            if (!panel) {
                panel = vscode.window.createWebviewPanel('budgetdsl', 'Budget DSL Preview', {
                    viewColumn: vscode.ViewColumn.Beside, preserveFocus: true
                }, { enableScripts: true, localResourceRoots: [] });
                // JavaScript je potreban za lokalni SVG grafikon iz izveštaja.
                panel.onDidDispose(() => {
                    panel = undefined;
                    previewDocument = undefined;
                    clearTimeout(timer);
                    requestId++;
                });
            }
            panel.title = `Budget: ${path.basename(document.fileName)}`;
            panel.reveal(vscode.ViewColumn.Beside, true);
            showMessage('Priprema simulacije…');
            refreshPreview();
        }),
        { dispose() { clearTimeout(timer); panel?.dispose(); } }
    );
}

// LanguageClient šalje shutdown i exit i uredno zatvara server pri gašenju ekstenzije.
function deactivate() {
    return client?.stop();
}

module.exports = { activate, deactivate };
