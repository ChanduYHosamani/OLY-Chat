from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db_connection
from flask import Flask, render_template, request, jsonify, session
from dotenv import load_dotenv
from openai import OpenAI
import mysql.connector
import os
import sys
import threading
import uuid

from chat_router import build_ai_request, conversation_store, route_message
from olympic_data import preload_index

# Load .env file
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

# Connect to OpenAI
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6-luna")

_PRELOAD_STARTED = False
_PRELOAD_LOCK = threading.Lock()


def _start_background_preload():
    global _PRELOAD_STARTED
    with _PRELOAD_LOCK:
        if _PRELOAD_STARTED:
            return
        _PRELOAD_STARTED = True
        threading.Thread(target=preload_index, daemon=True).start()


# Warm Olympic index automatically when imported inside Gunicorn or Render
if (
    "gunicorn" in (sys.argv[0] if sys.argv else "").lower()
    or "gunicorn" in os.getenv("SERVER_SOFTWARE", "").lower()
    or os.getenv("RENDER", "").lower() == "true"
):
    _start_background_preload()


def _get_chat_session_id():
    chat_session_id = session.get("chat_session_id")
    if not chat_session_id:
        chat_session_id = str(uuid.uuid4())
        session["chat_session_id"] = chat_session_id
    return chat_session_id


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({"status": "ok"}), 200

# ===============================
# REGISTRATION
# ===============================

@app.route("/register", methods=["POST"])
def register():

    data = request.get_json() or {}

    name = data.get("name", "").strip()
    email = data.get("email", "").strip()
    password = data.get("password", "").strip()

    if not name or not email or not password:
        return jsonify({
            "success": False,
            "message": "All fields are required."
        })

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            "SELECT id FROM users WHERE email = %s",
            (email,)
        )

        if cursor.fetchone():
            return jsonify({
                "success": False,
                "message": "Email already registered."
            })

        hashed_password = generate_password_hash(password)

        cursor.execute(
            """
            INSERT INTO users (name, email, password_hash)
            VALUES (%s, %s, %s)
            """,
            (name, email, hashed_password)
        )

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Registration successful!"
        })

    except mysql.connector.Error as db_err:
        print("REGISTER DB ERROR:", db_err)
        return jsonify({
            "success": False,
            "message": "Database service is temporarily unavailable. Please try again shortly."
        }), 503

    except Exception as e:
        print("REGISTER ERROR:", e)
        return jsonify({
            "success": False,
            "message": "Unable to complete registration right now."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()

# ===============================
# LOGIN
# ===============================

@app.route("/login", methods=["POST"])
def login():

    data = request.get_json() or {}

    email = data.get("email", "").strip()
    password = data.get("password", "").strip()

    if not email or not password:
        return jsonify({
            "success": False,
            "message": "Email and password are required."
        })

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT id, name, email, password_hash
            FROM users
            WHERE email = %s
            """,
            (email,)
        )

        user = cursor.fetchone()

        if not user or not check_password_hash(
            user["password_hash"], password
        ):
            return jsonify({
                "success": False,
                "message": "Invalid email or password."
            })

        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        session["user_email"] = user["email"]

        return jsonify({
            "success": True,
            "message": f"Welcome back, {user['name']}!"
        })

    except mysql.connector.Error as db_err:
        print("LOGIN DB ERROR:", db_err)
        return jsonify({
            "success": False,
            "message": "Database service is temporarily unavailable. Please try again shortly."
        }), 503

    except Exception as e:
        print("LOGIN ERROR:", e)
        return jsonify({
            "success": False,
            "message": "Unable to complete login right now."
        }), 500

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()



# ===============================
# SAVE CHAT HISTORY
# ===============================

def save_chat_history(message, response):
    if "user_id" not in session:
        return

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
            INSERT INTO chat_history (user_id, message, response)
            VALUES (%s, %s, %s)
        """

        cursor.execute(query, (
            session["user_id"],
            message,
            response
        ))

        connection.commit()

    except Exception as e:
        print("CHAT HISTORY ERROR:", e)

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()


# ===============================
# CHAT
# ===============================

def _format_athlete_fallback(athlete):
    return f"""
🏅 {athlete['name']}

🌍 Country: {athlete['team']}
🏃 Sport: {athlete['sport']}

🥇 Gold: {athlete['medals']['Gold']}
🥈 Silver: {athlete['medals']['Silver']}
🥉 Bronze: {athlete['medals']['Bronze']}

🎯 Events:
{chr(10).join("• " + event for event in athlete['events'])}
"""


@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json() or {}
    message = data.get("message", "").strip()

    if not message:
        return jsonify({
            "response": "Please enter a message."
        })

    chat_session_id = _get_chat_session_id()
    user_name = session.get("user_name")
    history = conversation_store.get_history(chat_session_id)
    last_athletes = conversation_store.get_last_athletes(chat_session_id)

    routing = route_message(
        message,
        user_name=user_name,
        history=history,
        last_athletes=last_athletes,
    )

    # 1. Fast natural conversational path (greetings, thanks, goodbyes, etc.)
    if routing["route"] == "casual_fast":
        answer = routing["fast_reply"]
        conversation_store.append_turn(
            chat_session_id, message, answer, route="casual_fast"
        )
        save_chat_history(message, answer)
        return jsonify({
            "response": answer
        })

    # 2. OpenAI-powered response (general chat, Olympic, athlete, or mixed)
    instructions, input_messages = build_ai_request(
        message,
        routing,
        history=history,
        user_name=user_name,
    )

    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            instructions=instructions,
            input=input_messages,
        )

        answer = response.output_text

    except Exception as e:
        print("AI CHAT ERROR:", e)

        if routing["athletes"] and routing["athlete_is_strict"]:
            answer = _format_athlete_fallback(routing["athletes"][0])
        else:
            return jsonify({
                "response": "❌ Sorry, I couldn't connect to the AI right now."
            })

    conversation_store.append_turn(
        chat_session_id,
        message,
        answer,
        route=routing["route"],
        athletes=routing["athletes"] if routing["athletes"] else None,
    )
    save_chat_history(message, answer)

    return jsonify({
        "response": answer
    })

# ===============================
# GET CHAT HISTORY
# ===============================

@app.route("/chat-history", methods=["GET"])
def get_chat_history():

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please login first."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT id, message, response, created_at
            FROM chat_history
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT 100
            """,
            (session["user_id"],)
        )

        history = cursor.fetchall()

        return jsonify({
            "success": True,
            "history": history
        })

    except Exception as e:
        print("CHAT HISTORY ERROR:", e)

        return jsonify({
            "success": False,
            "message": "Unable to load chat history."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()

# ===============================
# DELETE INDIVIDUAL CHAT
# ===============================

@app.route("/delete-chat/<int:chat_id>", methods=["DELETE"])
def delete_chat(chat_id):

    if "user_id" not in session:
        return jsonify({
            "success": False,
            "message": "Please login first."
        }), 401

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            DELETE FROM chat_history
            WHERE id = %s AND user_id = %s
            """,
            (chat_id, session["user_id"])
        )

        connection.commit()

        if cursor.rowcount == 0:
            return jsonify({
                "success": False,
                "message": "Chat not found."
            }), 404

        return jsonify({
            "success": True,
            "message": "Chat deleted successfully."
        })

    except Exception as e:
        print("DELETE CHAT ERROR:", e)

        return jsonify({
            "success": False,
            "message": "Unable to delete chat."
        }), 500

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()
# ===============================
# SESSION CHECK
# ===============================

@app.route("/session", methods=["GET"])
def check_session():
    if "user_id" in session:
        return jsonify({
            "logged_in": True,
            "user_name": session["user_name"]
        })

    return jsonify({
        "logged_in": False
    })


# ===============================
# LOGOUT
# ===============================

@app.route("/new-chat", methods=["POST"])
def new_chat():
    conversation_store.clear(session.get("chat_session_id"))
    return jsonify({
        "success": True,
        "message": "Started a new chat."
    })


@app.route("/logout", methods=["POST"])
def logout():
    conversation_store.clear(session.get("chat_session_id"))
    session.clear()

    return jsonify({
        "success": True,
        "message": "You have logged out successfully."
    })


# ===============================
# RUN APPLICATION
# ===============================

if __name__ == "__main__":
    debug_mode = os.getenv("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    if not debug_mode or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        _start_background_preload()
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)