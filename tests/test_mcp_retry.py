from __future__ import annotations

import pytest


def _scope(retry_module, *, sku: str = "YF96400660", group: str = "group-0002"):
    return retry_module.RetryScope(
        sku=sku,
        version="v012",
        reference_group=group,
        analysis_sha256="a" * 64,
        prompt_sha256="b" * 64,
        asset_fingerprint="c" * 64,
    )


def _asset(retry_module, name: str, address: str):
    return retry_module.McpAsset(name=name, kind="image", sha256="d" * 64, address=address)


def test_retry_reuses_only_current_scope_and_requests_only_missing_assets():
    import kling_workflow.mcp_retry as retry_module
    from kling_workflow.mcp_retry import InMemoryAssetCache, McpRetryCoordinator

    cache = InMemoryAssetCache()
    current = _scope(retry_module)
    other = _scope(retry_module, sku="OTHER")
    cache.put(current, {
        "front": _asset(retry_module, "front", "mcp://front"),
        "back": _asset(retry_module, "back", "mcp://back"),
    })
    cache.put(other, {
        "front": _asset(retry_module, "front", "mcp://other-front"),
    })

    coordinator = McpRetryCoordinator(
        cache=cache,
        scope=current,
        required_assets=("front", "back", "action"),
    )
    plan = coordinator.plan()

    assert plan.analysis_reused is True
    assert plan.prompt_reused is True
    assert plan.reupload == ("action",)
    assert plan.reused == ("back", "front")
    assert coordinator.cached_addresses() == {
        "front": "mcp://front",
        "back": "mcp://back",
    }
    assert "other-front" not in coordinator.cached_addresses().values()


def test_resource_invalid_reupload_does_not_reanalyze_or_rebuild_prompt():
    import kling_workflow.mcp_retry as retry_module
    from kling_workflow.mcp_retry import InMemoryAssetCache, McpRetryCoordinator

    scope = _scope(retry_module)
    cache = InMemoryAssetCache()
    cache.put(scope, {"front": _asset(retry_module, "front", "mcp://front")})
    coordinator = McpRetryCoordinator(cache=cache, scope=scope, required_assets=("front", "action"))
    coordinator.plan()

    coordinator.mark_invalid(("front",))
    plan = coordinator.plan()
    assert plan.reupload == ("front", "action")
    assert coordinator.analysis_calls == 0
    assert coordinator.prompt_build_calls == 0
    assert coordinator.cache.get(scope, "front") is None


def test_generation_is_submitted_once_then_polling_is_separate():
    import kling_workflow.mcp_retry as retry_module
    from kling_workflow.mcp_retry import InMemoryAssetCache, McpRetryCoordinator

    scope = _scope(retry_module)
    cache = InMemoryAssetCache()
    cache.put(scope, {"front": _asset(retry_module, "front", "mcp://front")})
    coordinator = McpRetryCoordinator(cache=cache, scope=scope, required_assets=("front", "action"))
    coordinator.accept_uploads({"action": _asset(retry_module, "action", "mcp://action")})

    create_calls: list[dict[str, str]] = []

    def create(addresses):
        create_calls.append(dict(addresses))
        return "generation-123"

    generation_id = coordinator.submit_once(create)
    assert generation_id == "generation-123"
    assert coordinator.state == "polling"
    assert create_calls == [{"action": "mcp://action", "front": "mcp://front"}]

    assert coordinator.submit_once(create) == "generation-123"
    assert len(create_calls) == 1
    assert coordinator.poll(lambda generation: {"status": "succeed", "id": generation}) == {
        "status": "succeed",
        "id": "generation-123",
    }
    assert coordinator.analysis_calls == 0
    assert coordinator.prompt_build_calls == 0


def test_unknown_creation_result_blocks_retry_and_addresses_never_persisted(tmp_path):
    import kling_workflow.mcp_retry as retry_module
    from kling_workflow.mcp_retry import InMemoryAssetCache, McpRetryCoordinator

    scope = _scope(retry_module)
    cache = InMemoryAssetCache()
    cache.put(scope, {"front": _asset(retry_module, "front", "https://signed.example/front")})
    coordinator = McpRetryCoordinator(cache=cache, scope=scope, required_assets=("front",))

    with pytest.raises(RuntimeError, match="creation result is unknown"):
        coordinator.submit_once(lambda _addresses: None)
    assert coordinator.state == "creation_unknown"
    with pytest.raises(RuntimeError, match="retry is blocked"):
        coordinator.submit_once(lambda _addresses: "should-not-run")

    exported = coordinator.safe_metadata()
    assert "signed.example" not in repr(exported)
    assert "address" not in repr(exported)
    assert not list(tmp_path.iterdir())
