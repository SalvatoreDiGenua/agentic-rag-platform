# Il lease perso durante l'elaborazione viene simulato per verificare che il worker
# interrompa il lavoro in modo cooperativo.

from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

from app.services.collection_jobs import ClaimedJob, CollectionJobRunner


def test_global_stop_prevents_new_claim():
    stop = Event()
    stop.set()
    runner = CollectionJobRunner(Mock(), stop_event=stop)
    with patch(
        "app.services.collection_jobs.Session",
        side_effect=AssertionError("Must not access DB after stop"),
    ):
        assert runner.claim() is None


def test_lost_heartbeat_sets_cooperative_stop():
    job = ClaimedJob(uuid4(), uuid4(), "reindex", uuid4(), uuid4())
    stop = Mock()
    stop.wait.return_value = False
    runner = CollectionJobRunner(Mock())
    runner.heartbeat = Mock(return_value=False)
    runner._heartbeat_loop(job, stop)
    stop.set.assert_called_once()


def test_default_rebuild_forwards_immutable_job_and_stop():
    from app.services.collection_jobs import rebuild

    job = ClaimedJob(uuid4(), uuid4(), "reindex", uuid4(), uuid4())
    stop = Event()
    with patch("app.knowledge_graph.indexing.reindex_collection") as reindex:
        rebuild("engine", job.collection_id, job=job, stop_event=stop)
    assert reindex.call_args.kwargs["job_fence"].revision == job.revision
    assert reindex.call_args.kwargs["stop_event"] is stop
