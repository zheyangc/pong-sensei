"""Integration tests for Pong-Sensei FastAPI + SQLite endpoints."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from pong_sensei.api import create_app
from pong_sensei.gemini_pipeline import PongSenseiAI
from pong_sensei.models import (
    DrillPrescription,
    RallySegmentationOutput,
    RawRallyWindow,
    TacticalIssue,
    TacticalReport,
)


def _make_fake_ai() -> PongSenseiAI:
    seg_json = RallySegmentationOutput(
        rallies=[
            RawRallyWindow(start_sec=5.0, end_sec=10.0),
            RawRallyWindow(start_sec=16.0, end_sec=21.0),
            RawRallyWindow(start_sec=28.0, end_sec=33.0),
        ]
    ).model_dump_json()

    rep_json = TacticalReport(
        tldr="快速打标测试报告。",
        top_issues=[
            TacticalIssue(
                title="吃发球",
                impact="失分 1 次",
                evidence_rallies=[2],
                analysis="判断旋转偏慢。",
            )
        ],
        strengths=["正手进攻果断 [#1]。"],
        next_match_adjustments=["发球多变线。"],
        drills=[DrillPrescription(name="接发球多球", setup="发侧下旋", goal="稳定摆短")],
    ).model_dump_json()

    class FakeInteractions:
        def create(self, **kwargs):
            model = kwargs["model"]
            if "flash-lite" in model:
                return SimpleNamespace(
                    output_text=seg_json,
                    usage=SimpleNamespace(total_input_tokens=15000, total_output_tokens=150, total_tokens=15150),
                )
            return SimpleNamespace(
                output_text=rep_json,
                usage=SimpleNamespace(total_input_tokens=800, total_output_tokens=300, total_tokens=1100),
            )

    return PongSenseiAI(client=SimpleNamespace(interactions=FakeInteractions()))


def test_full_match_lifecycle_via_api(tmp_path: Path) -> None:
    app = create_app(data_dir=tmp_path, ai_factory=_make_fake_ai)
    client = TestClient(app)

    # 1. Create match from YouTube URL (BackgroundTasks runs synchronously in TestClient)
    res = client.post(
        "/api/matches/youtube",
        json={
            "title": "League vs Alex",
            "opponent_name": "Alex",
            "youtube_url": "https://www.youtube.com/watch?v=Tx8ylwTUj5U",
            "clip_start": "00:00",
            "clip_end": "03:00",
            "language": "zh",
        },
    )
    assert res.status_code == 200
    match_id = res.json()["match"]["id"]

    # 2. Fetch match detail after segmentation completed
    detail = client.get(f"/api/matches/{match_id}").json()
    assert detail["match"]["status"] == "ready_to_tag"
    assert len(detail["rallies"]) == 3
    assert detail["match"]["estimated_cost_usd"] < 0.01

    r1, r2, r3 = detail["rallies"]

    # 3. Rapid-tag rally #1 (Win, fh_winner) and rally #2 (Loss, receive_error + voice note)
    d1 = client.patch(
        f"/api/matches/{match_id}/rallies/{r1['id']}",
        json={"winner": "me", "tag_code": "fh_winner"},
    ).json()
    assert d1["stats"]["my_total_points"] == 1

    d2 = client.patch(
        f"/api/matches/{match_id}/rallies/{r2['id']}",
        json={"winner": "opponent", "tag_code": "receive_error", "note": "反手吃下旋下网"},
    ).json()
    assert d2["stats"]["opponent_total_points"] == 1
    assert d2["rallies"][1]["note"] == "反手吃下旋下网"

    # 4. Toggle game divider before rally #3 -> rally #3 becomes Game 2
    d3 = client.post(f"/api/matches/{match_id}/rallies/{r3['id']}/toggle-game-divider").json()
    assert [r["game_no"] for r in d3["rallies"]] == [1, 1, 2]

    # 5. Flip first server of Game 1 -> r1 & r2 become opponent's serve
    d4 = client.post(f"/api/matches/{match_id}/games/1/flip-first-server").json()
    assert [r["server"] for r in d4["rallies"][:2]] == ["opponent", "opponent"]

    # 6. Generate text-only tactical report
    d5 = client.post(f"/api/matches/{match_id}/report", json={"language": "zh"}).json()
    assert d5["report"] is not None
    assert d5["report"]["is_stale"] is False
    assert d5["report"]["report"]["top_issues"][0]["evidence_rallies"] == [2]

    # 7. Editing a rally marks existing report stale
    d6 = client.patch(
        f"/api/matches/{match_id}/rallies/{r3['id']}",
        json={"winner": "me", "tag_code": "bh_winner"},
    ).json()
    assert d6["report"]["is_stale"] is True

    # 8. Download Markdown report
    md_res = client.get(f"/api/matches/{match_id}/report.md")
    assert md_res.status_code == 200
    assert "Pong-Sensei 比赛复盘报告" in md_res.text

    # 9. List matches & delete
    listed = client.get("/api/matches").json()
    assert len(listed) == 1
    assert listed[0]["tagged_rallies"] == 3

    del_res = client.delete(f"/api/matches/{match_id}")
    assert del_res.status_code == 200
    assert client.get("/api/matches").json() == []
