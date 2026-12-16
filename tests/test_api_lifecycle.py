import asyncio
import unittest
from unittest.mock import patch

import api_server


class ApiLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_voice_disabled_does_not_start_worker(self):
        with (
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "false"},
                clear=False,
            ),
            patch.object(api_server, "acquire_instance_lock") as acquire,
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(api_server.master, "start_background_services") as start,
            patch.object(
                api_server.master,
                "stop_background_services",
                return_value={},
            ) as stop,
            patch.object(api_server.threading, "Thread") as thread,
        ):
            async with api_server.lifespan(api_server.app):
                acquire.assert_called_once()
                start.assert_called_once()
                thread.assert_not_called()

            stop.assert_called_once()
            release.assert_called_once()


    async def test_voice_worker_starts_and_stops_cleanly(self):
        thread = unittest.mock.MagicMock()
        thread.is_alive.return_value = False

        with (
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "true"},
                clear=False,
            ),
            patch.object(api_server, "acquire_instance_lock") as acquire,
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(api_server.master, "start_background_services") as start,
            patch.object(
                api_server.master,
                "stop_background_services",
                return_value={},
            ) as stop,
            patch.object(
                api_server.threading,
                "Thread",
                return_value=thread,
            ) as thread_factory,
        ):
            async with api_server.lifespan(api_server.app):
                thread_factory.assert_called_once()
                thread.start.assert_called_once()
                acquire.assert_called_once()
                start.assert_called_once()

                stop_event = thread_factory.call_args.kwargs["args"][0]
                self.assertFalse(stop_event.is_set())

            self.assertTrue(stop_event.is_set())
            thread.join.assert_called_once_with(timeout=25)
            thread.is_alive.assert_called_once()
            stop.assert_called_once()
            release.assert_called_once()


    async def test_voice_worker_timeout_retains_instance_lock(self):
        thread = unittest.mock.MagicMock()
        thread.is_alive.return_value = True

        with (
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "true"},
                clear=False,
            ),
            patch.object(api_server, "acquire_instance_lock") as acquire,
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(api_server.master, "start_background_services"),
            patch.object(
                api_server.master,
                "stop_background_services",
                return_value={},
            ) as stop,
            patch.object(
                api_server.threading,
                "Thread",
                return_value=thread,
            ),
        ):
            async with api_server.lifespan(api_server.app):
                thread.start.assert_called_once()

            acquire.assert_called_once()
            thread.join.assert_called_once_with(timeout=25)
            thread.is_alive.assert_called_once()
            stop.assert_called_once()
            release.assert_not_called()


    async def test_voice_thread_start_failure_still_cleans_up(self):
        thread = unittest.mock.MagicMock()
        thread.start.side_effect = RuntimeError("thread start failed")

        with (
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "true"},
                clear=False,
            ),
            patch.object(api_server, "acquire_instance_lock") as acquire,
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(api_server.master, "start_background_services") as start,
            patch.object(
                api_server.master,
                "stop_background_services",
                return_value={},
            ) as stop,
            patch.object(
                api_server.threading,
                "Thread",
                return_value=thread,
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "thread start failed"):
                async with api_server.lifespan(api_server.app):
                    self.fail("Lifespan should not reach its yield.")

            acquire.assert_called_once()
            start.assert_called_once()
            thread.start.assert_called_once()
            thread.join.assert_not_called()
            thread.is_alive.assert_not_called()
            stop.assert_called_once()
            release.assert_called_once()


    async def test_lock_is_acquired_before_services_start(self):
        events = []

        with (
            patch.object(
                api_server,
                "acquire_instance_lock",
                side_effect=lambda: events.append("lock"),
            ),
            patch.object(
                api_server,
                "release_instance_lock",
                side_effect=lambda: events.append("release"),
            ),
            patch.object(
                api_server.master,
                "start_background_services",
                side_effect=lambda: events.append("start"),
            ),
            patch.object(
                api_server.master,
                "stop_background_services",
                side_effect=lambda: events.append("stop") or {},
            ),
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "false"},
                clear=False,
            ),
        ):
            async with api_server.lifespan(api_server.app):
                self.assertEqual(events, ["lock", "start"])

        self.assertEqual(
            events,
            ["lock", "start", "stop", "release"],
        )

    async def test_service_shutdown_failure_retains_instance_lock(self):
        with (
            patch.object(api_server, "acquire_instance_lock") as acquire,
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(api_server.master, "start_background_services"),
            patch.object(
                api_server.master,
                "stop_background_services",
                return_value={"telegram": "worker did not stop"},
            ),
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "false"},
                clear=False,
            ),
        ):
            async with api_server.lifespan(api_server.app):
                acquire.assert_called_once()

            release.assert_not_called()

    async def test_lock_acquisition_failure_does_not_start_services(self):
        with (
            patch.object(
                api_server,
                "acquire_instance_lock",
                side_effect=RuntimeError("already running"),
            ),
            patch.object(api_server, "release_instance_lock") as release,
            patch.object(
                api_server.master,
                "start_background_services",
            ) as start,
            patch.object(
                api_server.master,
                "stop_background_services",
            ) as stop,
        ):
            with self.assertRaisesRegex(RuntimeError, "already running"):
                async with api_server.lifespan(api_server.app):
                    self.fail("Lifespan should not start.")

            start.assert_not_called()
            stop.assert_not_called()
            release.assert_not_called()
    async def test_pending_speech_finishes_before_instance_lock_release(self):
        events = []
        speech_release = asyncio.Event()

        async def finish_speech():
            await speech_release.wait()
            events.append("speech_finished")

        with (
            patch.object(api_server, "acquire_instance_lock"),
            patch.object(
                api_server,
                "release_instance_lock",
                side_effect=lambda: events.append("lock_released"),
            ) as release,
            patch.object(api_server.master, "start_background_services"),
            patch.object(
                api_server.master,
                "stop_background_services",
                side_effect=lambda: events.append("services_stopped") or {},
            ),
            patch.dict(
                "os.environ",
                {"ENIGM0_ENABLE_VOICE": "false"},
                clear=False,
            ),
        ):
            async with api_server.lifespan(api_server.app):
                speech_task = asyncio.create_task(finish_speech())
                api_server.app.state.speech_tasks.add(speech_task)

                asyncio.get_running_loop().call_later(
                    0.02,
                    speech_release.set,
                )

        self.assertTrue(speech_task.done())
        self.assertLess(
            events.index("speech_finished"),
            events.index("lock_released"),
        )
        release.assert_called_once()
        api_server.app.state.speech_tasks.discard(speech_task)


    async def test_pending_speech_timeout_retains_instance_lock(self):
        pending_speech = asyncio.get_running_loop().create_future()
        speech_tasks = api_server.app.state.speech_tasks
        speech_tasks.add(pending_speech)

        async def fake_wait(tasks, timeout=None):
            self.assertEqual(timeout, 25)
            return set(), set(tasks)

        try:
            with (
                patch.object(api_server, "acquire_instance_lock"),
                patch.object(
                    api_server,
                    "release_instance_lock",
                ) as release,
                patch.object(api_server.master, "start_background_services"),
                patch.object(
                    api_server.master,
                    "stop_background_services",
                    return_value={},
                ),
                patch.object(
                    api_server.asyncio,
                    "wait",
                    new=fake_wait,
                ),
                patch.dict(
                    "os.environ",
                    {"ENIGM0_ENABLE_VOICE": "false"},
                    clear=False,
                ),
            ):
                async with api_server.lifespan(api_server.app):
                    pass

            release.assert_not_called()

        finally:
            speech_tasks.discard(pending_speech)
            if not pending_speech.done():
                pending_speech.cancel()

if __name__ == "__main__":
    unittest.main()
