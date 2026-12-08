"""Tests for handlers of the v1 API."""

import json
from typing import cast

import pytest
from httpx2 import AsyncClient
from safir.arq import MockArqQueue
from safir.dependencies.arq import arq_dependency
from safir.metrics import MockEventPublisher

from noteburst.events import events_dependency


@pytest.mark.asyncio
async def test_post_nbexec(
    client: AsyncClient, sample_ipynb: str, sample_ipynb_executed: str
) -> None:
    """Test ``POST /v1/``, sending a notebook to execute."""
    events = await events_dependency()

    arq_queue = await arq_dependency()
    assert isinstance(arq_queue, MockArqQueue)

    response = await client.post(
        "/noteburst/v1/notebooks/",
        json={
            "ipynb": sample_ipynb,
            "kernel_name": "LSST",
        },
    )
    assert response.status_code == 202
    data = response.json()
    assert data["status"] == "queued"
    job_url = data["self_url"]
    assert job_url == response.headers["Location"]
    job_id = data["job_id"]

    pub = cast("MockEventPublisher", events.enqueue_nbexec_success).published
    pub.assert_published_all([{"username": "user"}])

    response = await client.get(job_url)
    assert response.status_code == 200
    data2 = response.json()
    assert data == data2

    assert "source" not in data2
    assert "ipynb" not in data2

    # Request the job with the source ipynb included
    response = await client.get(job_url, params={"source": "true"})
    assert response.status_code == 200
    data = response.json()
    assert data["source"] == sample_ipynb

    # Toggle the job to in-progress; the status should update
    await arq_queue.set_in_progress(job_id)
    response = await client.get(job_url)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "in_progress"

    # Toggle the job to complete
    result = json.dumps(
        {
            "notebook": sample_ipynb_executed,
            "resources": {},
            "error": None,
        }
    )
    await arq_queue.set_complete(job_id, result=result)
    response = await client.get(job_url)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "complete"
    assert data["success"] is True
    assert data["ipynb"] == sample_ipynb_executed

    # Request a job that doesn't exist
    response = await client.get("/noteburst/v1/notebooks/unknown")
    assert response.status_code == 404
    data = response.json()
    print(data)
    assert data["detail"][0]["type"] == "unknown_job"
    assert data["detail"][0]["loc"] == ["path", "job_id"]
    assert data["detail"][0]["msg"] == "Job not found"


@pytest.mark.asyncio
async def test_post_nbexec_timeout_too_long(
    client: AsyncClient, sample_ipynb: str
) -> None:
    """Test that a request timeout that could outlive the worker's absolute
    nbexec timeout is rejected rather than enqueued.
    """
    response = await client.post(
        "/noteburst/v1/notebooks/",
        json={"ipynb": sample_ipynb, "timeout": "2h"},
    )
    assert response.status_code == 422
    data = response.json()
    assert data["detail"][0]["loc"] == ["body", "timeout"]
    assert "NOTEBURST_WORKER_NBEXEC_JOB_TIMEOUT" in data["detail"][0]["msg"]
