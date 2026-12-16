from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from ..config import Profile, sanitized
from ..models import RunReport
from ..reports import compare_runs, markdown
from ..store import Store
from .jobs import Jobs


def register(
    app: FastAPI, store: Store, jobs: Jobs, templates: Jinja2Templates, csrf: str
) -> None:
    def page(
        request: Request, view: str, *, status: int = 200, **values: object
    ) -> Response:
        return templates.TemplateResponse(
            request, "page.html", {"view": view, **values}, status_code=status
        )

    async def fields(request: Request, *allowed: str) -> dict[str, str]:
        form = await request.form()
        if form.get("csrf") != csrf:
            raise HTTPException(403)
        if set(form) - {"csrf", *allowed} or len(form.multi_items()) != len(form):
            raise HTTPException(422)
        return {k: str(v) for k, v in form.items() if k != "csrf" and v != ""}

    def profile(key: str) -> Profile:
        found = store.profiles().get(key)
        if not found:
            raise HTTPException(404, "Profile not found")
        return found

    def report(key: str) -> RunReport:
        found = store.get_run(key)
        if not found:
            raise HTTPException(404, "Run not found")
        return found

    @app.get("/")
    async def overview(request: Request) -> Response:
        profiles = store.profiles()
        latest = {key: next(iter(store.list_runs(key, 1)), None) for key in profiles}
        return page(
            request, "Overview", profiles=profiles, latest=latest, jobs=store.jobs()
        )

    @app.get("/edit")
    async def edit(request: Request, key: str = "") -> Response:
        return page(
            request,
            "Edit profile" if key else "New profile",
            values=profile(key).model_dump() if key else {},
            original=key,
        )

    @app.post("/profiles")
    async def save(request: Request) -> Response:
        data = await fields(request, "original", *Profile.model_fields)
        original = data.pop("original", "")
        key = data.get("id", "")
        if original and (key != original or original not in store.profiles()):
            raise HTTPException(422)
        if not original and key in store.profiles():
            return page(
                request,
                "New profile",
                values=data,
                error="That ID already exists. Choose another ID.",
                status=422,
            )
        try:
            values: dict[str, object] = dict(data)
            values["expected_status"] = int(data.get("expected_status", "200"))
            values["comparable_ws"] = data.get("comparable_ws") == "on"
            selected = Profile.model_validate(values)
            selected.targets()
        except ValueError:
            return page(
                request,
                "Edit profile" if original else "New profile",
                original=original,
                values={},
                error="Check the ID, status, endpoint schemes and named Redis variable. Use loopback for direct checks. Credentials belong in the environment.",
                status=422,
            )
        store.save_profile(selected)
        return RedirectResponse(f"/preview/{key}", 303)

    @app.get("/preview/{key}")
    async def preview(request: Request, key: str) -> Response:
        selected = profile(key)
        try:
            targets = {
                k: sanitized(t.url) if t else None
                for k, t in selected.targets().items()
            }
        except ValueError:
            return page(
                request,
                "Configuration unavailable",
                error="Check the named Redis variable before running.",
                status=422,
            )
        return page(request, "Preview", profile=selected, targets=targets)

    @app.post("/run/{key}")
    async def launch(request: Request, key: str) -> Response:
        await fields(request)
        selected = profile(key)
        try:
            selected.targets()
        except ValueError:
            raise HTTPException(422, "Check the Redis variable.") from None
        run_id = jobs.start(selected)
        if not run_id:
            return page(
                request,
                "Busy",
                error="A check is already running. Try again when it finishes.",
                status=409,
            )
        return RedirectResponse(f"/runs/{run_id}", 303)

    @app.get("/runs/{key}")
    async def detail(request: Request, key: str, attempt: int = 0) -> Response:
        job = store.jobs().get(key)
        if job:
            return page(
                request, "Run status", job=job, key=key, attempt=max(0, attempt)
            )
        return page(request, "Run details", report=report(key))

    @app.get("/runs/{key}/{kind}")
    async def download(key: str, kind: str) -> Response:
        if kind not in ("json", "markdown"):
            raise HTTPException(404)
        result = report(key)
        suffix = "md" if kind == "markdown" else "json"
        return Response(
            markdown(result) if suffix == "md" else result.model_dump_json(),
            media_type="text/markdown" if suffix == "md" else "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{result.run_id}.{suffix}"'
            },
        )

    @app.get("/history")
    async def history(request: Request, profile_id: str = "") -> Response:
        return page(
            request,
            "History",
            runs=store.list_runs(profile_id or None, 1000),
            selected=profile_id,
            jobs=store.jobs(),
        )

    @app.get("/compare")
    async def compare(request: Request, before: str, after: str) -> Response:
        first, last = report(before), report(after)
        try:
            diff = compare_runs(first, last)
        except ValueError:
            return page(
                request,
                "Comparison",
                error="Select two runs from the same profile.",
                status=422,
            )
        return page(request, "Comparison", diff=diff, first=first, last=last)

    @app.get("/settings")
    async def settings(request: Request) -> Response:
        return page(request, "Settings", count=store.retention())

    @app.post("/settings")
    async def retain(request: Request) -> Response:
        data = await fields(request, "count", "confirm")
        try:
            count = int(data.get("count", ""))
            if count < store.retention() and not data.get("confirm"):
                raise ValueError
            store.set_retention(count)
        except ValueError:
            return page(
                request,
                "Settings",
                count=store.retention(),
                status=422,
                error="Choose 1–1000 and confirm pruning when reducing retention.",
            )
        return RedirectResponse("/settings", 303)

    @app.post("/delete/{key}")
    async def delete(request: Request, key: str) -> Response:
        data = await fields(request, "confirm")
        if data.get("confirm") != "on":
            raise HTTPException(422, "Confirm deletion first.")
        if key == "_history":
            store.clear_history()
        else:
            store.delete_profile(profile(key).id)
        return RedirectResponse("/", 303)
