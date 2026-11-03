from .helper import priority_rank


def condition_active(condition, targets, month):
    if condition.__class__.__name__ == "GoalCompleteCondition":
        return targets[condition.target].is_complete
    return condition.fromMonth <= month <= condition.toMonth


def execute_plan(plan, targets, month, allocate, contribute, eligible):
    handled = set()
    base = list(plan.payments) + list(plan.allocations) if plan else []
    conditional = (
        {
            a.target
            for b in plan.whenBlocks
            for a in list(b.payments) + list(b.allocations)
        }
        if plan
        else set()
    )
    base_names = {a.target for a in base}
    actions = [(a.target, a) for a in base]
    actions += [
        (name, None) for name in targets if name not in base_names | conditional
    ]

    def run_actions(actions):
        for name, allocation in sorted(
            actions,
            key=lambda pair: priority_rank(
                getattr(targets.get(pair[0]), "priority", None)
            ),
        ):
            if name in targets and not eligible(targets[name]):
                continue
            if allocation is None:
                contribute(targets[name])
            else:
                allocate(allocation)
            handled.add(name)

    run_actions(actions)
    if plan:
        blocks = sorted(
            plan.whenBlocks,
            key=lambda b: (
                b.planPriority.value
                if b.planPriority
                else min(
                    (
                        priority_rank(getattr(targets.get(a.target), "priority", None))
                        for a in list(b.payments) + list(b.allocations)
                    ),
                    default=99,
                )
            ),
        )
        for block in blocks:
            if condition_active(block.condition, targets, month):
                run_actions(
                    [
                        (a.target, a)
                        for a in list(block.payments) + list(block.allocations)
                    ]
                )
    run_actions(
        [
            (name, None)
            for name in targets
            if name in conditional and name not in handled
        ]
    )
