import unittest
from unittest.mock import patch

from monitoring import Monitor, MonitoringConfig, read_monitoring, summarize
from test_exam_flow import ExamFlowHarness


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.monitor = Monitor(0, 1000)

    def feed(self, start, end, state, direction=None):
        for tick in range(start, end):
            self.monitor.observe(tick / 10, state, direction)

    def test_episode_tolerates_blink_and_emits_two_distinct_levels(self):
        self.feed(0, 25, "outside", "left")
        self.feed(25, 27, "blinking")
        self.feed(27, 57, "outside", "left")
        self.feed(57, 64, "inside")
        report = self.monitor.snapshot(6.4, final=True)
        self.assertEqual(read_monitoring(report), report)
        data = summarize(report)
        self.assertEqual(data["directions"], {"left": 1})
        self.assertEqual(data["warnings"], 2)
        self.assertAlmostEqual(data["outside"], 5.5)
        self.assertAlmostEqual(data["longest"], 5.7)
        self.assertIsNone(self.monitor.warning)

    def test_recurrence_counts_episodes_and_respects_cooldown(self):
        self.monitor = Monitor(0, 1000, MonitoringConfig(cooldown=1))
        for start in (0, 30, 60):
            self.feed(start, start + 23, "outside", "right")
            self.feed(start + 23, start + 30, "inside")
        report = self.monitor.snapshot(9, final=True)
        self.assertEqual(summarize(report)["directions"], {"right": 3})
        levels = [e["level"] for e in report["events"] if e["kind"] == "warning"]
        self.assertEqual(levels, ["discreet", "discreet", "recurrence"])

    def test_camera_unavailable_is_not_a_deviation(self):
        self.monitor.observe(0, "camera_off")
        report = self.monitor.snapshot(30, final=True)
        data = summarize(report)
        self.assertEqual((data["outside"], data["valid"], data["warnings"]), (0, 0, 0))
        self.assertEqual(data["directions"], {})

    def test_stalled_frames_do_not_extend_an_episode(self):
        self.feed(0, 10, "outside", "up")
        self.monitor.observe(20, "outside", "up")
        report = self.monitor.snapshot(20, final=True)
        self.assertAlmostEqual(summarize(report)["outside"], .9)
        self.assertEqual(summarize(report)["warnings"], 0)

    def test_submission_snapshot_does_not_close_live_state(self):
        self.feed(0, 21, "outside", "down")
        snapshot = self.monitor.snapshot(2.1, final=True)
        self.feed(21, 25, "outside", "down")
        self.assertEqual(summarize(snapshot)["warnings"], 0)
        self.assertEqual(self.monitor.warning, "discreet")

    def test_separate_tracking_states_and_invalid_payload(self):
        for at, state in enumerate(("blinking", "no_face", "tracking_lost", "camera_off")):
            self.monitor.observe(at, state)
        report = self.monitor.snapshot(4, final=True)
        self.assertEqual([event["state"] for event in report["events"]],
                         ["blinking", "no_face", "tracking_lost", "camera_off"])
        self.assertEqual(summarize(report)["valid"], 0)
        self.assertIsNone(read_monitoring({**report, "valid": 5}))



class MonitoringFlowTest(ExamFlowHarness, unittest.TestCase):
    def start_exam(self):
        self.start_supervisor("1")
        self.connect_participant()
        self.wait_for(self.supervisor.release_button.isEnabled, "Liberar prova")
        self.supervisor.release_button.click()
        self.wait_for(self.exam.start_button.isEnabled, "Iniciar prova")
        self.exam.start_button.click()
        self.wait_for(lambda: self.exam.phase == "started", "Confirmar início")

    def submit(self):
        for question, group in self.exam.groups.items():
            self.choose(question, group.buttons()[0].property("option_id"))
        self.confirm_delivery()
        self.wait_for(lambda: self.exam.phase == "submitted", "Confirmar entrega")

    def test_developer_session_with_no_camera_keeps_report_without_gaze_metrics(self):
        self.start_exam()
        attempt = self.exam.attempt_id
        self.submit()
        report_ui = self.supervisor.monitoring_report
        report = report_ui._reports[attempt]
        self.assertEqual(summarize(report)["valid"], 0)
        self.assertIn("Sem rastreamento válido", report_ui.metrics.value.text())
        self.assertEqual([event["state"] for event in report["events"]], ["camera_off"])
        self.supervisor.prepare_button.click()
        self.assertEqual(report_ui.attempts.count(), 1)
        self.assertFalse(self.supervisor.result_state.isVisible())
        self.assertEqual(self.supervisor.monitoring_history.count(), 0)

    def test_notice_and_events_survive_reconnect_and_final_delivery(self):
        clock = self.enterContext(patch("exam_ui.monotonic", return_value=100))
        self.start_exam()
        for tick in range(26):
            clock.return_value = 100 + tick / 10
            self.exam.sample_monitoring("outside", "left")
        self.assertTrue(self.exam.behavior_notice.isVisible())
        self.assertTrue(self.exam.questions.isEnabled())
        live = self.supervisor.monitoring_history
        self.wait_for(
            lambda: any("Aviso" in live.item(i).text() for i in range(live.count())),
            "Receber aviso pelo WebSocket",
        )
        self.participant.connection_button.click()
        self.assertTrue(self.exam.behavior_notice.isHidden())
        self.wait_for(lambda: not self.supervisor.server._attached, "Desconectar sessão")
        clock.return_value = 103
        self.connect_participant()
        self.wait_for(
            lambda: any(
                event.get("state") == "paused"
                for event in self.supervisor.server._attempt["monitoring"]["events"]
            ),
            "Recuperar eventos enviados durante a pausa",
        )
        for tick in range(31, 38):
            clock.return_value = 100 + tick / 10
            self.exam.sample_monitoring("inside")
        self.submit()
        report = self.supervisor.monitoring_report._reports[self.exam.attempt_id]
        result = summarize(report)
        self.assertEqual(result["warnings"], 1)
        self.assertEqual(result["directions"], {"left": 1})
        self.assertGreater(result["valid"], 0)
        self.assertTrue(self.supervisor.result_state.isVisible())
        self.assertTrue(self.exam.behavior_notice.isHidden())
