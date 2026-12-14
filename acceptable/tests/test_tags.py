# Copyright 2026 Canonical Ltd.  This software is licensed under the
# GNU Lesser General Public License version 3 (see the file LICENSE).
from argparse import Namespace

import pytest
import yaml

from acceptable import __main__ as main
from acceptable import lint, openapi
from acceptable._service import AcceptableService, APIMetadata


def _render_args(extension="md", name="Example") -> Namespace:
    return Namespace(
        extension=extension,
        name=name,
        page_template=main.TEMPLATES.get_template("api_group.md.j2"),
        index_template=main.TEMPLATES.get_template("index.md.j2"),
    )


def test_tags_are_normalized_in_metadata_and_openapi():
    metadata = APIMetadata()
    service = AcceptableService("store", group="bins", metadata=metadata)
    service.api(
        "/bins",
        "bin_download",
        introduced_at=1,
        tags=["download", "artifacts", "bins", "download"],
    )

    serialized, _ = metadata.serialize()
    assert set(serialized) == {"$version", "bins"}
    endpoint = serialized["bins"]["apis"]["bin_download"]
    assert endpoint["api_group"] == "bins"
    assert endpoint["tags"] == ["artifacts", "download"]

    spec = yaml.safe_load(openapi.dump(metadata))
    assert spec["paths"]["/bins"]["get"]["tags"] == ["artifacts", "bins", "download"]
    assert spec["tags"] == [
        {"name": "artifacts"},
        {"name": "bins"},
        {"name": "download"},
    ]


@pytest.mark.parametrize("tags", [None, [], (), ["bins", "bins"]])
def test_no_additional_tags_preserves_metadata_and_openapi(tags):
    metadata = APIMetadata()
    service = AcceptableService("store", group="bins", metadata=metadata)
    service.api("/bins", "bins", introduced_at=1, tags=tags)

    serialized, _ = metadata.serialize()
    assert "tags" not in serialized["bins"]["apis"]["bins"]
    spec = yaml.safe_load(openapi.dump(metadata))
    assert spec["paths"]["/bins"]["get"]["tags"] == ["bins"]


def test_default_group_does_not_add_a_default_openapi_tag():
    metadata = APIMetadata()
    service = AcceptableService("store", metadata=metadata)
    service.api("/tagged", "tagged", introduced_at=1, tags=["default", "download"])
    service.api("/untagged", "untagged", introduced_at=1)

    serialized, _ = metadata.serialize()
    assert serialized["default"]["apis"]["tagged"]["tags"] == ["download"]
    assert "tags" not in serialized["default"]["apis"]["untagged"]
    spec = yaml.safe_load(openapi.dump(metadata))
    assert spec["paths"]["/tagged"]["get"]["tags"] == ["download"]
    assert spec["paths"]["/untagged"]["get"]["tags"] == []


def test_adding_or_removing_tags_does_not_change_api_linting():
    old_metadata = APIMetadata()
    old_service = AcceptableService("store", group="bins", metadata=old_metadata)
    old_api = old_service.api("/bins", "bins", introduced_at=1)
    old_api.docs = "Documentation for bins"
    old, old_locations = old_metadata.serialize()

    new_metadata = APIMetadata()
    new_service = AcceptableService("store", group="bins", metadata=new_metadata)
    new_api = new_service.api("/bins", "bins", introduced_at=1, tags=["download"])
    new_api.docs = "Documentation for bins"
    new, new_locations = new_metadata.serialize()

    assert list(lint.metadata_lint(old, new, new_locations)) == []
    assert list(lint.metadata_lint(new, old, old_locations)) == []


def test_flat_toctree_lists_groups_sorted_by_title():
    metadata = APIMetadata()
    kernos = AcceptableService("store", group="kernos", metadata=metadata)
    images = AcceptableService("store", group="images", metadata=metadata)
    stores = AcceptableService(
        "store", group="iot", title="Dedicated Stores API", metadata=metadata
    )
    refresh = kernos.api("/refresh", "refresh", introduced_at=1, tags=["refresh"])
    refresh.docs = "Documentation for refresh"
    images_api = images.api("/images", "images", introduced_at=1)
    images_api.docs = "Documentation for images"
    stores_api = stores.api("/iot", "iot", introduced_at=1)
    stores_api.docs = "Documentation for iot"

    serialized, _ = metadata.serialize()
    index = dict(main.render_markdown(serialized, _render_args()))["en/index.md"]
    assert index.count("```{toctree}") == 1
    assert index.endswith(
        "```{toctree}\n:hidden:\n\nself\niot.md\nimages.md\nkernos.md\nrefresh.md\n```"
    )


@pytest.mark.parametrize("extension", ["md", "rst"])
def test_changelog_links_follow_the_documentation_extension(extension):
    metadata = APIMetadata()
    service = AcceptableService("store", group="bins", metadata=metadata)
    api = service.api("/bins", "bin_info", introduced_at=1)
    api.docs = "Documentation for bin_info"
    api.changelog(2, "Added bin info")
    args = _render_args(extension=extension)

    serialized, _ = metadata.serialize()
    index = dict(main.render_markdown(serialized, args))[f"en/index.{extension}"]
    assert f"[bin_info](bins.{extension}#bin_info): Added bin info" in index


def test_changelog_links_to_deprecated_apis_use_the_deprecated_anchor():
    metadata = APIMetadata()
    service = AcceptableService("store", group="bins", metadata=metadata)
    old_api = service.api("/old", "old_bin", introduced_at=1, deprecated_at=2)
    old_api.docs = "Documentation for old_bin"
    old_api.changelog(2, "Old")
    new_api = service.api("/new", "new_bin", introduced_at=1)
    new_api.docs = "Documentation for new_bin"
    new_api.changelog(2, "New")

    serialized, _ = metadata.serialize()
    pages = dict(main.render_markdown(serialized, _render_args()))
    assert "\n## old_bin **(DEPRECATED)**\n" in pages["en/bins.md"]
    assert "[old_bin](bins.md#old_bin-deprecated): Old" in pages["en/index.md"]
    assert "[new_bin](bins.md#new_bin): New" in pages["en/index.md"]
