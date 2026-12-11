import os
import time
import unittest
from unittest.mock import MagicMock, patch

import mysql.connector
import psycopg
from psycopg.rows import dict_row
from werkzeug.security import generate_password_hash

import app as oly_app
import chat_router
import database
import olympic_data


class TestConversationalRoutingAndSpeed(unittest.TestCase):
    def setUp(self):
        oly_app.app.config["TESTING"] = True
        self.client = oly_app.app.test_client()

    def test_casual_greetings_are_fast_and_skip_csv_and_openai(self):
        # Verify fast path never needs OpenAI and works in milliseconds
        casual_inputs = [
            "Hi",
            "Hello",
            "Hey",
            "Good morning",
            "Good evening",
            "How are you?",
            "how r u?",
            "What's up?",
            "What are you doing?",
            "Thanks",
            "thx",
            "Sorry",
            "Goodbye",
            "Bye",
        ]

        with patch.object(oly_app, "client") as mock_client, patch.object(
            oly_app, "save_chat_history"
        ):
            t0 = time.perf_counter()
            for msg in casual_inputs:
                res = self.client.post("/chat", json={"message": msg})
                self.assertEqual(res.status_code, 200)
                reply = res.get_json()["response"]
                self.assertTrue(len(reply) > 3, f"Empty reply for {msg}")
            elapsed_ms = (time.perf_counter() - t0) * 1000

            mock_client.responses.create.assert_not_called()
            self.assertLess(elapsed_ms, 500, f"Casual turns too slow: {elapsed_ms:.1f}ms")

    def test_greeting_with_question_routes_to_ai(self):
        routing_general = chat_router.route_message("Hi, can you explain recursion in Python?")
        self.assertEqual(routing_general["route"], "general_ai")

        routing_olympic = chat_router.route_message("Hello! How many medals did Michael Phelps win?")
        self.assertEqual(routing_olympic["route"], "athlete_ai")
        self.assertEqual(routing_olympic["athletes"][0]["name"], "Michael Fred Phelps, II")

    def test_general_ai_assistant_routing_and_typos(self):
        for msg in [
            "Tell me a joke",
            "What is photosynthesis?",
            "hw to fix list index out of range in pythn",
            "Explain HTTP vs HTTPS simply",
        ]:
            routing = chat_router.route_message(msg)
            self.assertEqual(routing["route"], "general_ai", f"Wrong route for: {msg}")
            self.assertEqual(routing["athletes"], [])

        # Ambiguous non-Olympic famous figure should NOT force Olympic answer
        hp_routing = chat_router.route_message("Who is Harry Potter?")
        self.assertEqual(hp_routing["route"], "general_ai")
        self.assertFalse(hp_routing["athlete_is_strict"])

    def test_olympic_and_mixed_routing(self):
        # General Olympic rules/history
        r1 = chat_router.route_message("What are the rules of Olympic badminton?")
        self.assertEqual(r1["route"], "olympic_ai")

        # Typo in famous athlete name
        r2 = chat_router.route_message("Micheal Phelps medals")
        self.assertEqual(r2["route"], "athlete_ai")
        self.assertEqual(r2["athletes"][0]["name"], "Michael Fred Phelps, II")

        # Multi-athlete comparison (both verified records attached)
        r3 = chat_router.route_message("Compare Michael Phelps and Usain Bolt")
        names = [a["name"] for a in r3["athletes"]]
        self.assertIn("Michael Fred Phelps, II", names)
        self.assertIn("Usain St. Leo Bolt", names)

        r3_strict = chat_router.route_message("Compare Olympic medals of Michael Phelps and Usain Bolt")
        self.assertEqual(r3_strict["route"], "athlete_ai")

        # Mixed programming + Olympic question
        r4 = chat_router.route_message(
            "Explain Python dictionaries and also tell me Usain Bolt's Olympic medals"
        )
        self.assertEqual(r4["route"], "mixed_ai")
        self.assertEqual(r4["athletes"][0]["name"], "Usain St. Leo Bolt")

    def test_multiturn_conversation_context_and_followups(self):
        fake_response = MagicMock()
        fake_response.output_text = "Michael Phelps won 23 gold medals. Would you like to know his events?"

        with patch.object(
            oly_app.client.responses, "create", return_value=fake_response
        ) as mock_create, patch.object(oly_app, "save_chat_history"):
            # Turn 1: Greeting (fast path)
            r1 = self.client.post("/chat", json={"message": "Hi"})
            self.assertEqual(r1.status_code, 200)
            mock_create.assert_not_called()

            # Turn 2: Athlete question
            r2 = self.client.post("/chat", json={"message": "Tell me about Michael Phelps"})
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(mock_create.call_count, 1)

            # Turn 3: Pronoun follow-up ("How many gold medals did he win?")
            fake_response.output_text = "He won 23 gold medals! Want me to list his swimming events?"
            r3 = self.client.post("/chat", json={"message": "How many gold medals did he win?"})
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(mock_create.call_count, 2)

            # Verify Turn 3 sent prior history AND verified athlete context
            call_kwargs = mock_create.call_args.kwargs
            input_msgs = call_kwargs["input"]
            self.assertGreaterEqual(len(input_msgs), 5)  # Hi + reply + Q2 + A2 + Q3
            self.assertIn("Michael Fred Phelps, II", input_msgs[-1]["content"])

            # Turn 4: "Yes" / "Ok" after assistant asked a question must route to OpenAI
            fake_response.output_text = "Here are his swimming events..."
            r4 = self.client.post("/chat", json={"message": "Ok"})
            self.assertEqual(r4.status_code, 200)
            self.assertEqual(mock_create.call_count, 3)

            # Logout clears conversation history
            self.client.post("/logout")
            r5 = self.client.post("/chat", json={"message": "Ok"})
            self.assertEqual(r5.status_code, 200)
            # After logout (no prior question), "Ok" takes fast path
            self.assertEqual(mock_create.call_count, 3)

    def test_homepage_and_new_chat_endpoint(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        for marker in [
            'id="sidebar"',
            'id="newChatButton"',
            'id="welcomeScreen"',
            'class="prompt-card"',
            'id="loginModal"',
            'id="registerModal"',
            'id="messageInput"',
            'id="sendButton"',
        ]:
            self.assertIn(marker, html)

        nc = self.client.post("/new-chat")
        self.assertEqual(nc.status_code, 200)
        self.assertTrue(nc.get_json()["success"])

    def test_health_endpoint_and_production_defaults(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json(), {"status": "ok"})
        self.assertFalse(oly_app.app.debug)

    def test_register_when_mysql_unavailable_returns_503_json(self):
        with patch.object(
            oly_app,
            "get_db_connection",
            side_effect=mysql.connector.errors.DatabaseError("Connection refused"),
        ):
            res = self.client.post(
                "/register",
                json={"name": "Alex", "email": "alex@example.com", "password": "secret"},
            )
        self.assertEqual(res.status_code, 503)
        data = res.get_json()
        self.assertIsNotNone(data)
        self.assertFalse(data["success"])
        self.assertIn("temporarily unavailable", data["message"].lower())

    def test_login_when_mysql_unavailable_returns_503_json(self):
        with patch.object(
            oly_app,
            "get_db_connection",
            side_effect=mysql.connector.errors.DatabaseError("Connection refused"),
        ):
            res = self.client.post(
                "/login",
                json={"email": "alex@example.com", "password": "secret"},
            )
        self.assertEqual(res.status_code, 503)
        data = res.get_json()
        self.assertIsNotNone(data)
        self.assertFalse(data["success"])
        self.assertIn("temporarily unavailable", data["message"].lower())

    def test_register_and_login_success_and_cleanup(self):
        mock_cursor = MagicMock()
        mock_cursor.fetchone.return_value = None
        mock_conn = MagicMock()
        mock_conn.cursor.return_value = mock_cursor

        with patch.object(oly_app, "get_db_connection", return_value=mock_conn):
            reg_res = self.client.post(
                "/register",
                json={"name": "Alex", "email": "alex@example.com", "password": "secret"},
            )

        self.assertEqual(reg_res.status_code, 200)
        self.assertTrue(reg_res.get_json()["success"])
        mock_conn.commit.assert_called_once()
        mock_cursor.close.assert_called_once()
        mock_conn.close.assert_called_once()

        login_cursor = MagicMock()
        login_cursor.fetchone.return_value = {
            "id": 42,
            "name": "Alex",
            "email": "alex@example.com",
            "password_hash": generate_password_hash("secret"),
        }
        login_conn = MagicMock()
        login_conn.cursor.return_value = login_cursor

        with patch.object(oly_app, "get_db_connection", return_value=login_conn):
            login_res = self.client.post(
                "/login",
                json={"email": "alex@example.com", "password": "secret"},
            )

        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.get_json()["success"])
        self.assertIn("Welcome back, Alex!", login_res.get_json()["message"])
        login_cursor.close.assert_called_once()
        login_conn.close.assert_called_once()

        ses_res = self.client.get("/session").get_json()
        self.assertTrue(ses_res["logged_in"])
        self.assertEqual(ses_res["user_name"], "Alex")
        self.client.post("/logout")

    def test_database_reads_mysql_env_vars(self):
        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": "",
                "DB_ENGINE": "",
                "MYSQL_HOST": "db.example.com",
                "MYSQL_PORT": "3307",
                "MYSQL_USER": "oly_user",
                "MYSQL_PASSWORD": "secret",
                "MYSQL_DATABASE": "oly_prod",
                "MYSQL_CONNECT_TIMEOUT": "15",
            },
            clear=False,
        ), patch.object(database.mysql.connector, "connect") as mock_connect:
            self.assertEqual(database.get_db_engine(), "mysql")
            database.get_db_connection()
            mock_connect.assert_called_once_with(
                host="db.example.com",
                port=3307,
                user="oly_user",
                password="secret",
                database="oly_prod",
                connection_timeout=15,
            )

    def test_database_selects_postgres_from_database_url_and_wraps_cursor(self):
        mock_raw_conn = MagicMock()
        mock_init_cur = MagicMock()
        mock_dict_cur = MagicMock()
        mock_tuple_cur = MagicMock()
        mock_raw_conn.cursor.side_effect = [mock_init_cur, mock_dict_cur, mock_tuple_cur]

        database._PG_INITIALIZED_URLS.clear()

        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgres://user:pass@pg.aivencloud.com:12345/defaultdb",
                "DB_ENGINE": "",
                "DB_CONNECT_TIMEOUT": "12",
                "PG_SSLMODE": "verify-ca",
                "PG_SSL_ROOTCERT": "/etc/secrets/ca.pem",
            },
            clear=False,
        ), patch.object(database.psycopg, "connect", return_value=mock_raw_conn) as mock_pg:
            self.assertEqual(database.get_db_engine(), "postgres")
            wrapped = database.get_db_connection()

            mock_pg.assert_called_once_with(
                "postgresql://user:pass@pg.aivencloud.com:12345/defaultdb",
                connect_timeout=12,
                sslmode="verify-ca",
                sslrootcert="/etc/secrets/ca.pem",
            )
            # Schema statements executed during initial connect
            self.assertEqual(
                mock_init_cur.execute.call_count,
                len(database.POSTGRES_SCHEMA_STATEMENTS),
            )
            mock_raw_conn.commit.assert_called_once()

            # dictionary=True translates to psycopg dict_row factory
            self.assertIs(wrapped.cursor(dictionary=True), mock_dict_cur)
            self.assertIs(wrapped.cursor(), mock_tuple_cur)
            self.assertEqual(mock_raw_conn.cursor.call_args_list[1].kwargs, {"row_factory": dict_row})
            self.assertEqual(mock_raw_conn.cursor.call_args_list[2].kwargs, {})

    def test_postgres_outage_returns_503_json_on_register_and_login(self):
        with patch.object(
            oly_app,
            "get_db_connection",
            side_effect=psycopg.OperationalError("Aiven PostgreSQL unreachable"),
        ):
            reg = self.client.post(
                "/register",
                json={"name": "Cloud User", "email": "cloud@example.com", "password": "secret"},
            )
            log = self.client.post(
                "/login",
                json={"email": "cloud@example.com", "password": "secret"},
            )
        self.assertEqual(reg.status_code, 503)
        self.assertFalse(reg.get_json()["success"])
        self.assertEqual(log.status_code, 503)
        self.assertFalse(log.get_json()["success"])

    def test_cached_csv_lookup_speed(self):
        # Warm index once
        olympic_data.preload_index()
        t0 = time.perf_counter()
        for q in ["Neeraj Chopra", "Simone Biles", "Katie Ledecky", "Usain Bolt"]:
            res = olympic_data.find_athlete_from_message(q)
            self.assertIsNotNone(res, f"Expected match for {q}")
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertLess(elapsed_ms, 50, f"Cached lookups took {elapsed_ms:.2f}ms")

        search_res = olympic_data.search_athletes("Neeraj Chopra")
        self.assertTrue(len(search_res) >= 1)
        self.assertEqual(search_res[0]["Name"], "Neeraj Chopra")
        summary = olympic_data.get_athlete_summary("Michael Fred Phelps, II")
        self.assertEqual(summary["medals"]["Gold"], 23)


if __name__ == "__main__":
    unittest.main(verbosity=2)
