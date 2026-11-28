import io
import json
import socket
import threading
import unittest
from dataclasses import replace
from unittest.mock import patch

import net
from game import Answer, Player, activity_prompt, draft_prompt, render_prompt
from protocol import (
    MAX_FRAME,
    Answer as WireAnswer,
    Choice,
    Finish,
    Hello,
    Message,
    Prompt,
    decode_frame,
    encode_frame,
    read_frame,
    read_optional_hello,
    valid_answer,
)


def run_in_thread(target):
    errors = []

    def worker():
        try:
            target()
        except Exception as error:  # surfaced by the test after joining
            errors.append(error)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread, errors


def join(thread, errors):
    thread.join(2)
    if thread.is_alive():
        raise AssertionError("worker thread did not finish")
    if errors:
        raise errors[0]


class Peer:
    def __init__(self, connection):
        self.connection = connection
        self.reader = connection.makefile("rb")

    def read(self):
        return read_frame(self.reader)

    def write(self, kind, payload):
        self.connection.sendall(encode_frame(kind, payload))

    def close(self):
        self.reader.close()
        self.connection.close()


class FrameTests(unittest.TestCase):
    def test_length_counts_utf8_bytes(self):
        frame = encode_frame("M", "héllo\n")
        self.assertEqual(frame, b"M7\nh\xc3\xa9llo\n")
        self.assertEqual(decode_frame(frame), ("M", "héllo\n"))

    def test_round_trip_from_buffered_reader(self):
        data = encode_frame("M", "first") + encode_frame("Q", "second\n")
        reader = io.BytesIO(data)
        self.assertEqual(read_frame(reader), ("M", "first"))
        self.assertEqual(read_frame(reader), ("Q", "second\n"))
        self.assertIsNone(read_frame(reader))

    def test_oversized_frame_is_rejected(self):
        with self.assertRaises(ValueError):
            encode_frame("M", "x" * (MAX_FRAME + 1))

    def test_malformed_frames_are_rejected(self):
        self.assertIsNone(decode_frame(b"no newline"))
        self.assertIsNone(decode_frame(b"bad\n"))
        self.assertIsNone(decode_frame(b"M3\nab"))
        self.assertIsNone(decode_frame(b"M999999\nabc"))


class HelloTests(unittest.TestCase):
    def test_structured_hello_is_detected(self):
        server, client = socket.socketpair()
        try:
            client.sendall(encode_frame("H", Hello(ui="web").to_json()))
            hello = read_optional_hello(server, 0.05)
            self.assertIsInstance(hello, Hello)
            self.assertEqual((hello.v, hello.structured, hello.ui), (1, True, "web"))
        finally:
            server.close()
            client.close()

    def test_silence_is_legacy(self):
        server, client = socket.socketpair()
        try:
            self.assertIsNone(read_optional_hello(server, 0.01))
        finally:
            server.close()
            client.close()

    def test_unknown_version_is_legacy(self):
        server, client = socket.socketpair()
        try:
            payload = json.dumps({"v": 2, "structured": True, "ui": "web"})
            client.sendall(encode_frame("H", payload))
            self.assertIsNone(read_optional_hello(server, 0.05))
        finally:
            server.close()
            client.close()

    def test_other_first_frame_is_legacy(self):
        server, client = socket.socketpair()
        try:
            client.sendall(encode_frame("M", "hello"))
            self.assertIsNone(read_optional_hello(server, 0.05))
        finally:
            server.close()
            client.close()


class StructuredPromptTests(unittest.TestCase):
    def test_draft_prompt_uses_card_choices(self):
        prompt = draft_prompt(Player(hand=[0, 26, 27]), is_throw=False)
        self.assertEqual(prompt.title, "Choose a card to draft.")
        self.assertEqual(prompt.mode, "cards")
        self.assertTrue(prompt.allow_text)
        self.assertEqual([choice.id for choice in prompt.choices], ["A", "*", "-"])
        self.assertEqual(prompt.choices[0].label, "The Bungle Bungles")
        self.assertEqual(
            prompt.choices[0].attributes,
            {
                "Number": "1",
                "Region": "Western Australia",
                "Collection": "Leaves",
                "Animal": "-",
                "Activity": "Indigenous Culture",
            },
        )
        throw = draft_prompt(Player(hand=[0]), is_throw=True)
        self.assertEqual(throw.title, "Choose your hidden Throw card.")

    def test_activity_prompt_uses_numbered_buttons(self):
        prompt = activity_prompt([(1, 2), (2, 4)])
        self.assertEqual(
            prompt.title,
            "Choose one activity to score. Each activity can be scored once per game.",
        )
        self.assertEqual(prompt.mode, "buttons")
        self.assertEqual([choice.id for choice in prompt.choices], ["0", "1", "2"])
        self.assertEqual(prompt.choices[0].label, "Skip")
        self.assertEqual(prompt.choices[0].attributes, {})
        self.assertEqual(prompt.choices[2].label, "Indigenous Culture")
        self.assertEqual(prompt.choices[2].attributes, {"Points": "4"})

    def test_prompt_json_round_trip(self):
        prompt = replace(
            draft_prompt(Player(hand=[0]), False), id="p1"
        )
        payload = prompt.to_json()
        self.assertEqual(json.loads(payload)["allowText"], True)
        self.assertEqual(json.loads(payload)["kind"], "prompt")
        self.assertEqual(Prompt.from_json(payload), prompt)


class LegacyRenderTests(unittest.TestCase):
    def test_card_question_matches_original_text(self):
        prompt = draft_prompt(Player(hand=[0, 26, 27]), False)
        expected = (
            "\nChoose a card to draft.\n"
            "  [A] The Bungle Bungles (1), Western Australia | Leaves | - | "
            "Indigenous Culture\n"
            "  [*] Port Arthur (7), Tasmania | Leaves | - | Indigenous Culture\n"
            "  [-] Richmond (7), Tasmania | - | Kangaroos | Swimming\n"
            "Type a card letter or symbol: "
        )
        self.assertEqual(render_prompt(prompt), expected)
        retried = replace(prompt, notice="That card is not in your hand. ")
        self.assertEqual(
            render_prompt(retried), "That card is not in your hand. " + expected
        )

    def test_number_question_matches_original_text(self):
        prompt = activity_prompt([(1, 2), (2, 4)])
        expected = (
            "\nChoose one activity to score. "
            "Each activity can be scored once per game.\n"
            "  0) Skip\n"
            "  1) Bushwalking, 2 points\n"
            "  2) Indigenous Culture, 4 points\n"
            "Type a number: "
        )
        self.assertEqual(render_prompt(prompt), expected)
        retried = replace(prompt, notice="That number is not one of the choices. ")
        self.assertEqual(
            render_prompt(retried), "That number is not one of the choices. " + expected
        )


class AnswerTests(unittest.TestCase):
    def test_valid_answer_checks_choice_ids(self):
        prompt = draft_prompt(Player(hand=[0]), False)
        self.assertTrue(valid_answer(prompt, "A"))
        self.assertFalse(valid_answer(prompt, "Z"))
        self.assertFalse(valid_answer(prompt, ""))
        text_prompt = Prompt("Name?", "text")
        self.assertTrue(valid_answer(text_prompt, "anything"))
        self.assertFalse(valid_answer(text_prompt, ""))

    def test_answer_json_requires_both_fields(self):
        self.assertEqual(
            WireAnswer.from_json('{"id":"p1","value":"A"}'),
            WireAnswer("p1", "A"),
        )
        with self.assertRaises(ValueError):
            WireAnswer.from_json('{"id":"p1"}')


class ExchangeTests(unittest.TestCase):
    def test_legacy_exchange_keeps_text_frames(self):
        server, client = socket.socketpair()
        exchange = net.ClientExchange(server, hello_timeout=0.01)
        peer = Peer(client)
        prompt = draft_prompt(Player(hand=[0]), False)
        answer = Answer()
        observed = {}

        def drive():
            observed["connected"] = exchange.send("Connected as Player 0.\n", None)
            observed["asked"] = exchange.send(prompt, answer)
            observed["finish"] = exchange.finish()
            observed["structured"] = exchange.structured

        thread, errors = run_in_thread(drive)
        try:
            self.assertEqual(peer.read(), ("M", "Connected as Player 0.\n"))
            self.assertEqual(peer.read(), ("Q", render_prompt(prompt)))
            peer.write("A", "A")
            self.assertEqual(peer.read(), ("F", ""))
            join(thread, errors)
            self.assertEqual(
                observed,
                {
                    "connected": True,
                    "asked": True,
                    "finish": True,
                    "structured": False,
                },
            )
            self.assertEqual(answer.value, "A")
        finally:
            peer.close()
            exchange.channel.close()

    def test_structured_exchange_validates_answers(self):
        server, client = socket.socketpair()
        peer = Peer(client)
        peer.write("H", Hello(ui="web").to_json())
        exchange = net.ClientExchange(server, hello_timeout=0.1)
        prompt = draft_prompt(Player(hand=[0]), False)
        answer = Answer()

        def drive():
            exchange.send(prompt, answer)
            exchange.finish()

        thread, errors = run_in_thread(drive)
        try:
            first = self._expect_prompt(peer, "p1")
            self.assertEqual(first.mode, "cards")

            peer.write("A", "not json")
            self._expect_error(peer, "Invalid answer.")
            second = self._expect_prompt(peer, "p2")

            peer.write("A", WireAnswer(first.id, "A").to_json())
            self._expect_error(peer, "does not match the current prompt")
            third = self._expect_prompt(peer, "p3")

            peer.write("A", WireAnswer(third.id, "Z").to_json())
            self._expect_error(peer, "not one of the choices")
            fourth = self._expect_prompt(peer, "p4")

            peer.write("A", WireAnswer(fourth.id, "A").to_json())
            kind, payload = peer.read()
            self.assertEqual(kind, "F")
            self.assertEqual(Finish.from_json(payload).text, "Game finished.")
            join(thread, errors)
            self.assertTrue(exchange.structured)
            self.assertEqual(answer.value, "A")
        finally:
            peer.close()
            exchange.channel.close()

    def _expect_prompt(self, peer, prompt_id):
        kind, payload = peer.read()
        self.assertEqual(kind, "P")
        prompt = Prompt.from_json(payload)
        self.assertEqual(prompt.id, prompt_id)
        return prompt

    def _expect_error(self, peer, fragment):
        kind, payload = peer.read()
        self.assertEqual(kind, "M")
        self.assertIn(fragment, Message.from_json(payload).text)


class ClientTests(unittest.TestCase):
    def test_client_announces_hello_and_uses_ui(self):
        server, client = socket.socketpair()
        peer = Peer(server)
        observed = {}

        def serve():
            kind, payload = peer.read()
            observed["hello"] = (kind, Hello.from_json(payload))
            peer.write("M", Message(text="hi\n").to_json())
            question = Prompt(
                "Choose a card to draft.",
                "cards",
                [Choice("A", "The Bungle Bungles")],
                id="p1",
            )
            peer.write("P", question.to_json())
            observed["answer"] = peer.read()
            peer.write("F", Finish().to_json())

        thread, errors = run_in_thread(serve)

        class RecordingUi:
            def __init__(self):
                self.messages = []
                self.questions = []
                self.done = False

            def show(self, message):
                self.messages.append(message)

            def ask(self, prompt):
                self.questions.append(prompt)
                return "A"

            def finished(self):
                self.done = True

        ui = RecordingUi()
        try:
            with patch.object(net.socket, "create_connection", return_value=client):
                net.run_client("localhost", ui)
            join(thread, errors)
            self.assertEqual(observed["hello"][0], "H")
            self.assertTrue(observed["hello"][1].structured)
            self.assertEqual(ui.messages, ["hi\n"])
            self.assertEqual(ui.questions[0].id, "p1")
            self.assertEqual(
                observed["answer"][0], "A"
            )
            self.assertEqual(
                WireAnswer.from_json(observed["answer"][1]), WireAnswer("p1", "A")
            )
            self.assertTrue(ui.done)
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()
