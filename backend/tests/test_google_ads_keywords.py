"""Google Ads request contract, provenance, caching, failure handling and project isolation."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from src.clients.google_ads_client import GoogleAdsKeywordClient
from src.core.exceptions import ConnectorError
from src.models.inventory import InventoryArtifact, GSCQueryStat
from src.models.keywords import MasterKeywordRecord
from src.models.project import ProjectConnectorUpsert
from src.models.topical_map import TopicalMapDraft, TopicalCluster
from src.stages.stage3_keyword_research import run_stage3_keyword_research, _load_keyword_csv_records
from src.stages.strategy_common import ARTIFACT_INVENTORY, ARTIFACT_TOPICAL_MAP_DRAFT
from src.utils.exporters import write_json_artifact
from tests.test_free_serp_and_fallback import _make_runtime


CONFIG = {"google_ads_enabled": True, "google_ads_customer_id": "123-456-7890",
          "google_ads_login_customer_id": "987-654-3210", "google_ads_api_version": "v26"}
CREDS = {"google_ads_client_id": "client-secret-id", "google_ads_client_secret": "secret-value",
         "google_ads_refresh_token": "refresh-secret-value"}


def connector(tmp_path: Path, **kwargs):
    return GoogleAdsKeywordClient(config=dict(CONFIG), credentials=dict(CREDS), cache_dir=tmp_path,
                                  project_id=kwargs.pop("project_id", "project-a"),
                                  sleep_fn=lambda _: None, **kwargs)


def test_request_contract_close_variants_missing_zero_and_cache(tmp_path):
    conn = connector(tmp_path)
    calls = []

    def send(_client, url, **kwargs):
        calls.append((url, kwargs))
        request = httpx.Request("POST", url)
        if url.endswith("/token"):
            assert kwargs["data"]["grant_type"] == "refresh_token"
            return httpx.Response(200, json={"access_token": "access-secret-value"}, request=request)
        assert url == "https://googleads.googleapis.com/v26/customers/1234567890:generateKeywordHistoricalMetrics"
        assert kwargs["headers"]["login-customer-id"] == "9876543210"
        assert "developer-token" not in kwargs["headers"]
        assert kwargs["json"]["geoTargetConstants"] == ["geoTargetConstants/2704"]
        assert kwargs["json"]["language"] == "languageConstants/1040"
        assert kwargs["json"]["keywordPlanNetwork"] == "GOOGLE_SEARCH"
        return httpx.Response(200, request=request, json={"results": [
            {"text": "car", "closeVariants": ["cars"],
             "keywordMetrics": {"avgMonthlySearches": "1000", "competitionIndex": "88"}},
            {"text": "missing", "keywordMetrics": {"competitionIndex": "12"}},
            {"text": "zero", "keywordMetrics": {"avgMonthlySearches": "0"}},
        ]})

    with patch("httpx.Client.post", autospec=True, side_effect=send):
        rows = conn.get_historical_metrics(["car", "cars", "missing", "zero"])
        assert {r.keyword for r in rows} == {"car", "zero"}
        assert sum(r.volume_value for r in rows) == 1000  # no double counting car/cars
        assert all(r.keyword_difficulty is None and r.metric_provider == "GOOGLE_ADS" for r in rows)
        assert rows == conn.get_historical_metrics(["zero", "cars", "car", "missing"])
        assert len(calls) == 2  # second invocation hits the metrics cache, no token request
        connector(tmp_path, project_id="project-b").get_historical_metrics(["car", "cars", "missing", "zero"])
        assert len(calls) == 4  # project B must not reuse project A's cache
    for file in tmp_path.rglob("*.json"):
        content = file.read_text(encoding="utf-8")
        assert "secret-value" not in content
        assert "access-secret" not in content


@pytest.mark.parametrize("failure", ["oauth", "forbidden"])
def test_permission_errors_are_actionable_without_echoing_remote_secrets(tmp_path, failure):
    conn = connector(tmp_path)

    def send(_client, url, **kwargs):
        request = httpx.Request("POST", url)
        if url.endswith("/token") and failure != "oauth":
            return httpx.Response(200, request=request, json={"access_token": "secret-access"})
        return httpx.Response(400 if failure == "oauth" else 403,
                              request=request, json={"error": "secret-refresh-value"})

    with patch("httpx.Client.post", autospec=True, side_effect=send):
        result = conn.health_check()
    assert result.status == "ERROR"
    assert "secret-refresh-value" not in result.detail
    assert ("OAuth" if failure == "oauth" else "Basic/Standard") in result.detail
    assert not list(tmp_path.rglob("*.json"))


def test_retry_throttling_and_validation_before_network(tmp_path):
    conn = connector(tmp_path)
    count = 0

    def send(_client, url, **kwargs):
        nonlocal count
        request = httpx.Request("POST", url)
        if url.endswith("/token"):
            return httpx.Response(200, request=request, json={"access_token": "ok"})
        count += 1
        return httpx.Response(429 if count == 1 else 200, request=request, json={"results": []})

    with patch("httpx.Client.post", autospec=True, side_effect=send):
        assert conn.get_historical_metrics(["test"]) == []
    assert count == 2 and conn.retry_delays_recorded == [2.0]
    conn.config["google_ads_customer_id"] = "invalid"
    with patch("httpx.Client.post") as post:
        with pytest.raises(ConnectorError):
            conn.get_historical_metrics(["test"])
        post.assert_not_called()
    conn.config["google_ads_enabled"] = False
    assert conn.get_historical_metrics(["test"]) == []


def test_legacy_header_and_unmapped_canonical_close_variant(tmp_path):
    conn = connector(tmp_path)
    conn.credentials["google_ads_developer_token"] = "legacy-token"

    def send(_client, url, **kwargs):
        request = httpx.Request("POST", url)
        if url.endswith("/token"):
            return httpx.Response(200, request=request, json={"access_token": "ok"})
        assert kwargs["headers"]["developer-token"] == "legacy-token"
        return httpx.Response(200, request=request, json={"results": [
            {"text": "canonical", "closeVariants": ["requested"],
             "keywordMetrics": {"avgMonthlySearches": "120"}},
        ]})
    with patch("httpx.Client.post", autospec=True, side_effect=send):
        rows = conn.get_historical_metrics(["requested"])
    assert rows[0].keyword == "requested" and rows[0].volume_value == 120


@pytest.mark.parametrize("api_fails", [False, True])
def test_stage3_enriches_unknown_keeps_csv_kd_and_gsc_proxy(tmp_path, api_fails):
    csv = tmp_path / "keywords.csv"
    csv.write_text("keyword,search_volume,kd\nexisting,200,42\n", encoding="utf-8")
    runtime = _make_runtime(tmp_path, csv_fallback_path=str(csv))
    runtime.project_service.upsert_connector_config(runtime.project.id, "dataforseo",
        ProjectConnectorUpsert(config=CONFIG, credentials=CREDS))
    write_json_artifact(TopicalMapDraft(
        project_id=runtime.project.id, project_slug=runtime.project.slug, domain=runtime.project.domain,
        central_entity="clinic", central_search_intent="clinic",
        clusters=[TopicalCluster(cluster_id="c1", cluster_name="clinic", section="CORE",
            pillar_type="COMMERCIAL_PILLAR", pillar_topic="clinic",
            seed_keywords=["existing", "discovered"], planned_subtopics=[])]),
        runtime.artifact_path(ARTIFACT_TOPICAL_MAP_DRAFT))
    write_json_artifact(InventoryArtifact(project_id=runtime.project.id, project_slug=runtime.project.slug,
        domain=runtime.project.domain, gsc_queries_summary=[
            GSCQueryStat(query="discovered", impressions=600, clicks=10, avg_position=5)]),
        runtime.artifact_path(ARTIFACT_INVENTORY))

    def enrich(_self, keywords, location_code, lang):
        assert "existing" not in keywords  # existing CSV volume is authoritative
        assert "discovered" in keywords
        if api_fails:
            raise ConnectorError("not authorized")
        return [MasterKeywordRecord(keyword="discovered", normalized_keyword="discovered",
            source="API", search_volume=1800, volume_value=1800, metric_provider="GOOGLE_ADS")]

    with patch("src.clients.dataforseo_client.DataForSEOConnector.get_autocomplete_ideas", return_value=[]), \
         patch.object(GoogleAdsKeywordClient, "get_historical_metrics", autospec=True, side_effect=enrich):
        result = run_stage3_keyword_research(runtime)
    rows = {r.keyword: r for r in result.keywords}
    assert rows["existing"].volume_value == 200 and rows["existing"].keyword_difficulty == 42
    assert rows["discovered"].gsc_exposure_monthly_proxy == 50
    assert rows["discovered"].keyword_difficulty is None
    if api_fails:
        assert rows["discovered"].metric_type == "GSC_EXPOSURE_PROXY"
        assert rows["discovered"].volume_value is None
    else:
        assert rows["discovered"].volume_value == 1800
        assert rows["discovered"].metric_provider == "GOOGLE_ADS"


def test_csv_ad_competition_is_not_seo_difficulty(tmp_path):
    file = tmp_path / "gkp.csv"
    file.write_text("Keyword,Avg. monthly searches,Competition (indexed value),KD\nclinic,100,90,12\n", encoding="utf-8")
    assert _load_keyword_csv_records(file)[0].keyword_difficulty == 12
