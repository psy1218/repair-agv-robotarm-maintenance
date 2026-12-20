import unittest
from unittest.mock import Mock, patch

from hardware.arm_single_joint_trial import trial


class SingleJointTrial(unittest.TestCase):
    def setUp(self):
        self.packet = Mock()
        self.sdk = Mock(COMM_SUCCESS=0)
        self.sdk.PacketHandler.return_value = self.packet
        self.sdk.SCS_LOWORD.side_effect = lambda raw: raw & 0xffff
        self.sdk.SCS_HIWORD.side_effect = lambda raw: raw >> 16
        self.sdk.SCS_TOHOST.side_effect = lambda raw, bit: -(
            raw & ~(1 << bit)) if raw & (1 << bit) else raw
        self.packet.read4ByteTxRx.side_effect = [
            (514, 0, 0), (514, 0, 0), (514, 0, 0),
            (534, 0, 0), (534, 0, 0), (534, 0, 0),
            (514, 0, 0), (514, 0, 0), (514, 0, 0)]
        self.packet.write2ByteTxRx.return_value = (0, 0)

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_bounded_single_joint(self, unused_sleep):
        result = trial(self.sdk, Mock(), 1, 1, 20, 150, 514)
        self.assertTrue(result["reached"])
        self.assertTrue(result["restored"])
        self.assertEqual(result["goal"], 534)
        self.assertEqual(self.packet.write2ByteTxRx.call_count, 3)
        self.assertEqual(
            [call.args[2:] for call in self.packet.write2ByteTxRx.call_args_list],
            [(46, 150), (42, 534), (42, 514)])

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_no_write_on_unstable_feedback(self, unused_sleep):
        self.packet.read4ByteTxRx.side_effect = [
            (514, 0, 0), (514 + (50 << 16), 0, 0), (514, 0, 0)]
        with self.assertRaises(ValueError):
            trial(self.sdk, Mock(), 1, 1, 5, 50, 514)
        self.packet.write2ByteTxRx.assert_not_called()

    def test_bad_parameters_never_write(self):
        for servo_id, delta, speed in ((5, 5, 50), (1, 21, 50),
                                       (1, 5, 0), (1, 0, 50)):
            with self.assertRaises(ValueError):
                trial(self.sdk, Mock(), servo_id, 1, delta, speed, 514)
        self.packet.write2ByteTxRx.assert_not_called()

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_ambiguous_write_is_not_retried(self, unused_sleep):
        self.packet.write2ByteTxRx.side_effect = [(0, 0), (-6, 0)]
        with self.assertRaises(IOError):
            trial(self.sdk, Mock(), 1, 1, 5, 50, 514)
        self.assertEqual(self.packet.write2ByteTxRx.call_count, 2)

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_no_return_command_without_outbound_confirmation(self, unused_sleep):
        self.packet.read4ByteTxRx.side_effect = (
            [(514, 0, 0)] * 3 + [(516, 0, 0)] * 20)
        result = trial(self.sdk, Mock(), 1, 1, 5, 50, 514)
        self.assertFalse(result["reached"])
        self.assertFalse(result["restored"])
        self.assertEqual(self.packet.write2ByteTxRx.call_count, 2)

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_stopped_three_counts_short_returns_to_start(self, unused_sleep):
        self.packet.read4ByteTxRx.side_effect = (
            [(516, 0, 0)] * 3 + [(533, 0, 0)] * 3 + [(519, 0, 0)] * 3)
        result = trial(self.sdk, Mock(), 1, 1, 20, 150, 516)
        self.assertTrue(result["reached"])
        self.assertTrue(result["restored"])
        self.assertEqual(
            [call.args[2:] for call in self.packet.write2ByteTxRx.call_args_list],
            [(46, 150), (42, 536), (42, 516)])

    @patch("hardware.arm_single_joint_trial.time.sleep")
    def test_repeated_outbound_trial_rejected_before_write(self, unused_sleep):
        self.packet.read4ByteTxRx.side_effect = [(533, 0, 0)] * 3
        with self.assertRaisesRegex(ValueError, "baseline"):
            trial(self.sdk, Mock(), 1, 1, 20, 150, 516)
        self.packet.write2ByteTxRx.assert_not_called()


if __name__ == "__main__":
    unittest.main()
