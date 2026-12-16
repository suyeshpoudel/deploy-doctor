from .models import RunReport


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
