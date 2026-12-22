"""Postgres persistence for conversations and delivery of channel messages."""
import hashlib
import os
import re
import uuid
from contextlib import contextmanager, nullcontext

from dotenv import dotenv_values
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id uuid PRIMARY KEY,
    ndr_id text UNIQUE NOT NULL,
    awb text NOT NULL,
    customer_ref text NOT NULL,
    reason text NOT NULL,
    channel_to text,
    state jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    reminder_at timestamptz,
    resolved_at timestamptz
);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS channel_to text;
CREATE TABLE IF NOT EXISTS messages (
    id bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    external_id text UNIQUE,
    role text NOT NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS opt_outs (
    customer_ref text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tms_operations (
    operation_ref text PRIMARY KEY,
    idempotency_key uuid UNIQUE NOT NULL,
    request_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS channel_outbox (
    id bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id),
    destination text NOT NULL,
    body text NOT NULL,
    status text NOT NULL DEFAULT 'pending'
);
CREATE INDEX IF NOT EXISTS messages_conversation ON messages(conversation_id, id);
"""


def customer_ref(phone):
    digits = re.sub(r"\D", "", phone)
    if len(digits) > 10:
        digits = digits[-10:]
    return hashlib.sha256(digits.encode()).hexdigest()


class Store:
    def __init__(self, dsn=None):
        config = dotenv_values(".env")
        self.dsn = dsn or os.getenv("DATABASE_URL") or config.get("DATABASE_URL") or "postgresql://localhost/ndr_rescue"

    @contextmanager
    def connection(self):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=3) as conn:
            yield conn

    def initialize(self):
        with self.connection() as conn:
            conn.execute(SCHEMA)

    def ping(self):
        with self.connection() as conn:
            conn.execute("SELECT 1")

    def reserve_tms_operation(self, operation_ref, request_hash):
        """Commit the key independently before any TMS write is sent."""
        with self.connection() as conn:
            conn.execute("""INSERT INTO tms_operations(operation_ref,idempotency_key,request_hash)
                VALUES (%s,%s,%s) ON CONFLICT (operation_ref) DO NOTHING""",
                (operation_ref, uuid.uuid4(), request_hash))
            row = conn.execute("""SELECT idempotency_key,request_hash FROM tms_operations
                WHERE operation_ref=%s""", (operation_ref,)).fetchone()
            if row["request_hash"] != request_hash:
                raise ValueError("Operation reference was reused for a different request")
            return str(row["idempotency_key"])

    def known_events(self, ids):
        with self.connection() as conn:
            rows = conn.execute("SELECT ndr_id FROM conversations WHERE ndr_id=ANY(%s)", (ids,)).fetchall()
            return {row["ndr_id"] for row in rows}

    def ingest(self, event, initial, language, channel_to=None, conn=None):
        ref = customer_ref(event["customer"]["phone"])
        with (nullcontext(conn) if conn else self.connection()) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("customer:" + ref,))
            suppressed = conn.execute("SELECT 1 FROM opt_outs WHERE customer_ref=%s", (ref,)).fetchone()
            if suppressed:
                return
            cid = uuid.uuid4()
            row = conn.execute(
                """INSERT INTO conversations(id,ndr_id,awb,customer_ref,reason,state,channel_to)
                   VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (ndr_id) DO NOTHING RETURNING id""",
                (cid, event["ndr_id"], event["awb"], ref, event["reason_code"],
                 Jsonb({"status": "active", "step": "start", "language": language,
                        "city": event["address"].get("city")}), channel_to),
            ).fetchone()
            if row:
                conn.execute("INSERT INTO messages(conversation_id,role,body) VALUES (%s,'agent',%s)", (cid, initial))
                if channel_to:
                    conn.execute("INSERT INTO channel_outbox(conversation_id,destination,body) VALUES (%s,%s,%s)",
                                 (cid, channel_to, initial))

    def process(self, cid, text, engine, external_id=None, channel_to=None):
        with self.connection() as conn:
            ref = conn.execute("SELECT customer_ref FROM conversations WHERE id=%s", (cid,)).fetchone()
            if not ref:
                return None
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("customer:" + ref["customer_ref"],))
            row = conn.execute("SELECT * FROM conversations WHERE id=%s FOR UPDATE", (cid,)).fetchone()
            if not row:
                return None
            if external_id and conn.execute("SELECT 1 FROM messages WHERE external_id=%s", (external_id,)).fetchone():
                return None
            # Serialize decisions for the same shipment across NDR conversations.
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (row["awb"],))
            state, reply = engine(row["state"], text, row["awb"])
            conn.execute("INSERT INTO messages(conversation_id,external_id,role,body) VALUES (%s,%s,'customer',%s)",
                         (cid, external_id, text))
            if state.get("status") == "stopped":
                conn.execute("INSERT INTO opt_outs(customer_ref) VALUES (%s) ON CONFLICT DO NOTHING", (row["customer_ref"],))
                conn.execute("""UPDATE conversations SET state=jsonb_set(state,'{status}','"stopped"'),
                             updated_at=now() WHERE customer_ref=%s AND id<>%s""", (row["customer_ref"], cid))
            self.save_state(conn, cid, state)
            if reply:
                conn.execute("INSERT INTO messages(conversation_id,role,body) VALUES (%s,'agent',%s)", (cid, reply))
                if channel_to:
                    conn.execute("UPDATE conversations SET channel_to=%s WHERE id=%s", (channel_to, cid))
                    conn.execute("INSERT INTO channel_outbox(conversation_id,destination,body) VALUES (%s,%s,%s)",
                                 (cid, channel_to, reply))
            return {"reply": reply, "pending_optout": state.get("pending_optout"), "awb": row["awb"]}

    def find_customer(self, phone):
        with self.connection() as conn:
            row = conn.execute("""SELECT id FROM conversations WHERE customer_ref=%s
                                  ORDER BY created_at DESC LIMIT 1""", (customer_ref(phone),)).fetchone()
            return row["id"] if row else None

    def claim_delivery(self):
        with self.connection() as conn:
            row = conn.execute("""SELECT o.* FROM channel_outbox o JOIN conversations c ON c.id=o.conversation_id
                WHERE o.status='pending' AND c.state->>'status'<>'stopped'
                AND NOT EXISTS (SELECT 1 FROM opt_outs x WHERE x.customer_ref=c.customer_ref)
                ORDER BY o.id LIMIT 1 FOR UPDATE OF o SKIP LOCKED""").fetchone()
            if row:
                # An uncertain send is never repeated automatically.
                conn.execute("UPDATE channel_outbox SET status='attempted' WHERE id=%s", (row["id"],))
            return row

    def delivery_result(self, row, ok):
        with self.connection() as conn:
            conn.execute("UPDATE channel_outbox SET status=%s WHERE id=%s", ("sent" if ok else "unconfirmed", row["id"]))
            if not ok:
                conn.execute("""UPDATE conversations SET state=jsonb_set(state,'{status}','"desk"')
                    WHERE id=%s AND state->>'status'='active'""", (row["conversation_id"],))

    @staticmethod
    def save_state(conn, cid, state):
        conn.execute("""UPDATE conversations SET state=%s, updated_at=now(),
                     resolved_at=CASE WHEN %s THEN COALESCE(resolved_at,now()) ELSE resolved_at END WHERE id=%s""",
                     (Jsonb(state), state.get("status") == "resolved", cid))

    def conversation(self, cid):
        with self.connection() as conn:
            row = conn.execute("SELECT id,awb,reason,state,created_at,updated_at FROM conversations WHERE id=%s", (cid,)).fetchone()
            if row:
                row["messages"] = conn.execute("SELECT role,body,created_at FROM messages WHERE conversation_id=%s ORDER BY id", (cid,)).fetchall()
            return row

    def inbox(self):
        with self.connection() as conn:
            return conn.execute("""SELECT id,awb,reason,state,created_at,updated_at FROM conversations
                                ORDER BY updated_at DESC""").fetchall()

    def desk(self, cid, take):
        from app.agent.engine import desk_state
        with self.connection() as conn:
            row = conn.execute("SELECT state FROM conversations WHERE id=%s FOR UPDATE", (cid,)).fetchone()
            state = desk_state(row["state"], take) if row else None
            if state is None:
                return False
            self.save_state(conn, cid, state)
            return True

    def reminders(self):
        from app.agent.engine import reminder
        with self.connection() as conn:
            rows = conn.execute("""SELECT id,state,created_at,reminder_at,channel_to FROM conversations
                WHERE state->>'status'='active'
                AND updated_at < now() - interval '60 minutes' FOR UPDATE SKIP LOCKED""").fetchall()
            for row in rows:
                state, reply = reminder(row["state"], bool(row["reminder_at"]))
                if not reply:
                    self.save_state(conn, row["id"], state)
                else:
                    conn.execute("INSERT INTO messages(conversation_id,role,body) VALUES (%s,'agent',%s)", (row["id"], reply))
                    if row["channel_to"]:
                        conn.execute("INSERT INTO channel_outbox(conversation_id,destination,body) VALUES (%s,%s,%s)",
                                     (row["id"], row["channel_to"], reply))
                    conn.execute("UPDATE conversations SET reminder_at=now(),updated_at=now() WHERE id=%s", (row["id"],))

    def pending_optouts(self):
        with self.connection() as conn:
            return conn.execute("""SELECT id,awb FROM conversations
                WHERE state->>'pending_optout'='true'""").fetchall()

    def desk_message(self, cid, template):
        from app.agent.engine import desk_reply
        with self.connection() as conn:
            row = conn.execute("SELECT state,channel_to FROM conversations WHERE id=%s FOR UPDATE", (cid,)).fetchone()
            reply = desk_reply(row["state"], template) if row else None
            if reply:
                conn.execute("INSERT INTO messages(conversation_id,role,body) VALUES (%s,'desk',%s)", (cid, reply))
                if row["channel_to"]:
                    conn.execute("INSERT INTO channel_outbox(conversation_id,destination,body) VALUES (%s,%s,%s)",
                                 (cid, row["channel_to"], reply))
            return bool(reply)

    def optout_confirmed(self, cid):
        with self.connection() as conn:
            conn.execute("""UPDATE conversations SET state=jsonb_set(state,'{pending_optout}','false')
                            WHERE id=%s""", (cid,))

    def metrics(self):
        with self.connection() as conn:
            return conn.execute("""SELECT count(*) AS total,
                count(*) FILTER (WHERE state->>'status'='resolved') AS resolved,
                count(*) FILTER (WHERE state->>'outcome' IN ('reattempt','address','prepaid')) AS rescue_actions,
                count(*) FILTER (WHERE state->>'status'='desk') AS desk,
                count(*) FILTER (WHERE state->>'status'='stopped') AS stopped,
                (SELECT count(*) FROM channel_outbox WHERE status='sent') AS channel_sends,
                percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (resolved_at-created_at))/3600)
                    FILTER (WHERE resolved_at IS NOT NULL) AS median_hours
                FROM conversations""").fetchone()
