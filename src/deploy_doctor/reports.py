from .models import CheckId, CheckResult, Frozen, RunReport, State


def terminal(report: RunReport) -> str:
    lines = [f"{report.profile_id} {report.status}  {report.run_id}"]
    for result in report.checks:
        status = f" HTTP {result.status}" if result.status else ""
        lines.append(
            f"{result.id}  {result.state}  {result.reason}{status}  {result.duration_ms} ms"
        )
    for f in report.findings:
        lines.append(f"[{', '.join(f.check_ids)}] {f.interpretation} {f.next_step}")
    return "\n".join(lines)


def markdown(report: RunReport) -> str:
    lines = [
        f"# Deploy Doctor · {report.status}",
        "",
        f"Profile `{report.profile_id}` · Run `{report.run_id}`",
        f"\n{report.timestamp.isoformat()} · {report.duration_ms} ms",
        f"\nConfiguration `{report.config_fingerprint}`",
        "",
        "| Check | State | Reason | HTTP | ms |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for r in report.checks:
        lines.append(
            f"| {r.id} | {r.state} | {r.reason} | {r.status or '—'} | {r.duration_ms} |"
        )
    for f in report.findings:
        lines.extend(
            [
                "",
                f"## {f.severity} · {', '.join(f.check_ids)}",
                "",
                f.observation,
                "",
                f.interpretation,
                "",
                f.next_step,
            ]
        )
    return "\n".join(lines) + "\n"


class Change(Frozen):
    id: CheckId
    before: CheckResult | None
    after: CheckResult | None

    def describe(self) -> str:
        def label(r: CheckResult | None) -> str:
            if r is None:
                return "absent"
            return f"{r.state} ({r.reason}{' ' + str(r.status) if r.status else ''})"

        note = ""
        if self.before is None:
            note = " added"
        elif self.after is None:
            note = " removed"
        elif self.before.state in (State.SKIPPED, State.ERROR) or self.after.state in (
            State.SKIPPED,
            State.ERROR,
        ):
            note = " unavailable for comparison"
        return f"{self.id}  {label(self.before)} → {label(self.after)}{note}"


class RunComparison(Frozen):
    config_changed: bool
    changes: tuple[Change, ...]


def compare_runs(before: RunReport, after: RunReport) -> RunComparison:
    if before.profile_id != after.profile_id:
        raise ValueError("Choose two runs of the same profile.")
    old = {r.id: r for r in before.checks}
    new = {r.id: r for r in after.checks}
    return RunComparison(
        config_changed=before.config_fingerprint != after.config_fingerprint,
        changes=tuple(
            Change(id=key, before=old.get(key), after=new.get(key)) for key in old | new
        ),
    )
