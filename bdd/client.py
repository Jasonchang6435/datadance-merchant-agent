def ask(ctx, task, **kwargs):
    payload = {"task": task, **kwargs}
    response = ctx.client.post("/agent/query", json=payload)
    ctx.requests_seen.append(payload)
    assert response.status_code == 200, (payload, response.text)
    body = response.json()
    assert body["error"] is None and body["tool_calls"] == 1, (payload, body)
    assert body["trace"] == [{"tool": task, "status": "ok"}, {"tool": "analyze", "status": "ok"}], body
    assert body["conclusion"]["source"] == "rule", body
    return body["result"]
