from importlib.metadata import metadata
from importlib.resources import files


def test_distribution():
    package = metadata("deploy-doctor")
    assert package["License-Expression"] == "MIT"
    assert package["Summary"]
    root = files("deploy_doctor.web")
    for asset in [
        "static/app.css",
        "static/start.js",
        "templates/start.html",
        "templates/page.html",
    ]:
        assert root.joinpath(asset).is_file()
