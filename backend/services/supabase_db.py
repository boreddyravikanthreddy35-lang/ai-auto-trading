"""
Supabase (PostgreSQL) compatibility adapter for SignalForge.
Mimics the Motor/MongoDB async API used throughout the backend.
All blocking supabase-py calls are wrapped in asyncio.to_thread()
so the FastAPI event loop is never blocked.
Includes seamless in-memory fallback if any table has not yet been migrated in Supabase.
"""
import asyncio
import atexit
import copy
import json
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from supabase import create_client, Client

logger = logging.getLogger(__name__)

_BACKUP_FILE = os.path.join(os.path.dirname(__file__), "..", "db_local_backup.json")
_MEMORY_STORE: Dict[str, List[Dict[str, Any]]] = {}
_MISSING_REMOTE_TABLES: set = set()
_STORE_LOCK = threading.RLock()

# Debounced background disk flush so writes return immediately without blocking on os.replace
_DIRTY = False
_FLUSH_TIMER: Optional[threading.Timer] = None
_FLUSH_DELAY_SECS = 0.8

# Thread-safe short-TTL read cache (immediately invalidated on any write to that table)
_READ_CACHE: Dict[Tuple[str, str], Tuple[float, Any]] = {}
_READ_CACHE_LOCK = threading.RLock()
_HOT_TABLE_TTLS: Dict[str, float] = {
    "users": 10.0,
    "user_account_controls": 8.0,
    "user_sessions": 6.0,
    "platform_config": 15.0,
    "subscriptions": 10.0,
    "user_settings": 10.0,
    "ai_trader_configs": 6.0,
    "ai_trader_vaults": 4.0,
    "bots": 6.0,
    "exchange_settings": 8.0,
    "exchange_api_keys": 8.0,
    "trading_accounts": 8.0,
}


def _cache_key(table: str, op: str, filter_dict: Dict, sort_col: Any = None, sort_desc: bool = True, lim: Any = None) -> Tuple[str, str]:
    try:
        fp = json.dumps(filter_dict or {}, sort_keys=True, default=str)
    except Exception:
        fp = str(filter_dict)
    return (table, f"{op}|{fp}|{sort_col}|{sort_desc}|{lim}")


def _cache_get(key: Tuple[str, str]):
    with _READ_CACHE_LOCK:
        hit = _READ_CACHE.get(key)
        if not hit:
            return False, None
        exp, val = hit
        if exp <= time.monotonic():
            _READ_CACHE.pop(key, None)
            return False, None
        return True, copy.deepcopy(val)


def _cache_set(key: Tuple[str, str], val: Any, ttl: float) -> None:
    if ttl <= 0:
        return
    with _READ_CACHE_LOCK:
        if len(_READ_CACHE) > 800:
            now = time.monotonic()
            expired = [k for k, (e, _) in _READ_CACHE.items() if e <= now]
            for k in expired:
                _READ_CACHE.pop(k, None)
            if len(_READ_CACHE) > 1200:
                _READ_CACHE.clear()
        _READ_CACHE[key] = (time.monotonic() + ttl, copy.deepcopy(val))


def invalidate_table_cache(table: Optional[str] = None) -> None:
    with _READ_CACHE_LOCK:
        if table is None:
            _READ_CACHE.clear()
        else:
            drop = [k for k in _READ_CACHE.keys() if k[0] == table]
            for k in drop:
                _READ_CACHE.pop(k, None)

# Keep high-churn log/telemetry collections bounded so local JSON persistence stays fast & small
_TABLE_MAX_ROWS: Dict[str, int] = {
    "ai_decisions": 400,
    "bot_runs": 300,
    "notifications": 200,
    "order_events": 300,
    "audit_logs": 300,
    "signal_runs": 200,
    "login_activity": 300,
    "user_sessions": 200,
    "admin_audit_logs": 1000,
    "trade_rejections": 500,
    "system_events": 400,
    "trading_logs": 400,
    "portfolio_snapshots": 300,
}


def _prune_table_rows(table: str) -> bool:
    cap = _TABLE_MAX_ROWS.get(table)
    if not cap:
        return False
    rows = _MEMORY_STORE.get(table)
    if not rows or len(rows) <= cap:
        return False
    _MEMORY_STORE[table] = rows[-cap:]
    return True


def _record_missing_if_404(table: str, exc: Exception) -> None:
    msg = str(exc)
    if "PGRST205" in msg or "404" in msg or "Could not find the table" in msg or "does not exist" in msg:
        _MISSING_REMOTE_TABLES.add(table)

def _load_memory_store():
    global _MEMORY_STORE
    with _STORE_LOCK:
        try:
            if os.path.exists(_BACKUP_FILE):
                with open(_BACKUP_FILE, "r", encoding="utf-8") as f:
                    _MEMORY_STORE = json.load(f)
                pruned = False
                for tbl_name in list(_TABLE_MAX_ROWS.keys()):
                    if _prune_table_rows(tbl_name):
                        pruned = True
                if pruned:
                    _save_memory_store()
        except Exception as e:
            logger.warning(f"Failed to load backup store: {e}")

def _flush_memory_store_now():
    global _DIRTY, _FLUSH_TIMER
    with _STORE_LOCK:
        _FLUSH_TIMER = None
        if not _DIRTY:
            return
        try:
            tmp_path = f"{_BACKUP_FILE}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(_MEMORY_STORE, f, separators=(",", ":"), default=str)
            os.replace(tmp_path, _BACKUP_FILE)
            _DIRTY = False
        except Exception as e:
            logger.warning(f"Failed to save backup store: {e}")


def _save_memory_store():
    """Schedule a debounced background flush to avoid blocking API writes on disk I/O."""
    global _DIRTY, _FLUSH_TIMER
    with _STORE_LOCK:
        _DIRTY = True
        if _FLUSH_TIMER is None:
            t = threading.Timer(_FLUSH_DELAY_SECS, _flush_memory_store_now)
            t.daemon = True
            _FLUSH_TIMER = t
            t.start()


atexit.register(_flush_memory_store_now)
_load_memory_store()

def _get_mem_table(table: str) -> List[Dict[str, Any]]:
    if table not in _MEMORY_STORE:
        _MEMORY_STORE[table] = []
    return _MEMORY_STORE[table]

def _doc_matches(doc: Dict, filter_dict: Dict) -> bool:
    if not filter_dict:
        return True
    for k, v in filter_dict.items():
        if k == "_id":
            continue
        doc_val = doc.get(k)
        if isinstance(v, dict):
            for op, op_val in v.items():
                if op == "$eq" and doc_val != op_val:
                    return False
                elif op == "$ne" and doc_val == op_val:
                    return False
                elif op == "$gt" and (doc_val is None or doc_val <= op_val):
                    return False
                elif op == "$gte" and (doc_val is None or doc_val < op_val):
                    return False
                elif op == "$lt" and (doc_val is None or doc_val >= op_val):
                    return False
                elif op == "$lte" and (doc_val is None or doc_val > op_val):
                    return False
                elif op == "$in" and doc_val not in op_val:
                    return False
                elif op == "$regex":
                    pat = str(op_val).lstrip("^")
                    if not re.search(pat, str(doc_val or "")):
                        return False
        else:
            if doc_val != v:
                return False
    return True

class _WriteResult:
    def __init__(self, matched=0, modified=0, deleted=0, inserted=0, upserted=False):
        self.matched_count  = matched
        self.modified_count = modified
        self.deleted_count  = deleted
        self.inserted_count = inserted
        self.upserted_id    = "upserted" if upserted else None

def _apply_filters(query, filters: Dict):
    for key, value in (filters or {}).items():
        if key == "_id":
            continue
        if isinstance(value, dict):
            for op, operand in value.items():
                if op == "$eq":
                    query = query.eq(key, operand)
                elif op == "$ne":
                    query = query.neq(key, operand)
                elif op == "$gt":
                    query = query.gt(key, operand)
                elif op == "$gte":
                    query = query.gte(key, operand)
                elif op == "$lt":
                    query = query.lt(key, operand)
                elif op == "$lte":
                    query = query.lte(key, operand)
                elif op == "$in":
                    query = query.in_(key, operand)
                elif op == "$regex":
                    pat = operand.lstrip("^")
                    if not operand.endswith("$"):
                        pat += "%"
                    query = query.like(key, pat)
        else:
            if value is None:
                query = query.is_(key, "null")
            elif isinstance(value, bool):
                query = query.eq(key, value)
            else:
                query = query.eq(key, value)
    return query

def _clean_doc(doc: Dict) -> Dict:
    return {k: v for k, v in doc.items() if k != "_id"}

class SupabaseCursor:
    def __init__(self, client: Client, table: str, filters: Dict):
        self._client   = client
        self._table    = table
        self._filters  = filters or {}
        self._sort_col: Optional[str] = None
        self._sort_desc = True
        self._limit_val: Optional[int] = None

    def sort(self, key, direction=-1):
        self._sort_col  = key
        self._sort_desc = (direction == -1)
        return self

    def limit(self, n: int):
        self._limit_val = n
        return self

    def _build_and_run(self, cap: Optional[int] = None):
        lim = self._limit_val or cap
        ttl = _HOT_TABLE_TTLS.get(self._table, 0.0)
        ck = _cache_key(self._table, "find", self._filters, self._sort_col, self._sort_desc, lim) if ttl > 0 else None
        if ck:
            hit, cached_val = _cache_get(ck)
            if hit:
                return cached_val

        rows = []
        if self._table not in _MISSING_REMOTE_TABLES:
            try:
                query = self._client.table(self._table).select("*")
                query = _apply_filters(query, self._filters)
                if self._sort_col:
                    query = query.order(self._sort_col, desc=self._sort_desc)
                if lim:
                    query = query.limit(lim)
                result = query.execute()
                rows = result.data or []
            except Exception as e:
                _record_missing_if_404(self._table, e)

        # If remote returned empty, check in-memory store
        with _STORE_LOCK:
            if not rows and self._table in _MEMORY_STORE:
                rows = [copy.deepcopy(doc) for doc in _get_mem_table(self._table) if _doc_matches(doc, self._filters)]
                if self._sort_col:
                    rows.sort(key=lambda x: x.get(self._sort_col) or "", reverse=self._sort_desc)

        out = rows[:lim] if lim else rows
        if ck:
            _cache_set(ck, out, ttl)
        return out

    async def to_list(self, length: Optional[int] = None) -> List[Dict]:
        cap = self._limit_val or length
        return await asyncio.to_thread(self._build_and_run, cap)

    def __await__(self):
        return self.to_list().__await__()

class SupabaseCollection:
    def __init__(self, client: Client, table: str):
        self._client = client
        self._table  = table

    async def find_one(self, filter_dict: Dict, projection=None) -> Optional[Dict]:
        def _sync():
            ttl = _HOT_TABLE_TTLS.get(self._table, 0.0)
            ck = _cache_key(self._table, "find_one", filter_dict) if ttl > 0 else None
            if ck:
                hit, cached_val = _cache_get(ck)
                if hit:
                    return cached_val

            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).select("*")
                    query = _apply_filters(query, filter_dict)
                    result = query.limit(1).execute()
                    if result.data:
                        row = result.data[0]
                        if ck:
                            _cache_set(ck, row, ttl)
                        return row
                except Exception as e:
                    _record_missing_if_404(self._table, e)
            with _STORE_LOCK:
                for doc in _get_mem_table(self._table):
                    if _doc_matches(doc, filter_dict):
                        row = copy.deepcopy(doc)
                        if ck:
                            _cache_set(ck, row, ttl)
                        return row
            if ck:
                _cache_set(ck, None, min(ttl, 4.0))
            return None
        return await asyncio.to_thread(_sync)

    def find(self, filter_dict: Dict = None, projection=None) -> SupabaseCursor:
        return SupabaseCursor(self._client, self._table, filter_dict or {})

    async def count_documents(self, filter_dict: Dict) -> int:
        def _sync():
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).select("*", count="exact")
                    query = _apply_filters(query, filter_dict)
                    result = query.execute()
                    if result.count is not None and result.count > 0:
                        return result.count
                except Exception as e:
                    _record_missing_if_404(self._table, e)
            with _STORE_LOCK:
                return sum(1 for doc in _get_mem_table(self._table) if _doc_matches(doc, filter_dict))
        return await asyncio.to_thread(_sync)

    async def insert_one(self, document: Dict) -> _WriteResult:
        doc = _clean_doc(document)
        def _sync():
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    self._client.table(self._table).insert(doc).execute()
                except Exception as e:
                    _record_missing_if_404(self._table, e)
            with _STORE_LOCK:
                _get_mem_table(self._table).append(copy.deepcopy(doc))
                _prune_table_rows(self._table)
                _save_memory_store()
            invalidate_table_cache(self._table)
            return _WriteResult(inserted=1)
        return await asyncio.to_thread(_sync)

    async def update_one(
        self,
        filter_dict: Dict,
        update_dict: Dict,
        upsert: bool = False,
    ) -> _WriteResult:
        if "$set" in update_dict:
            set_data = _clean_doc(update_dict["$set"])
        else:
            set_data = _clean_doc(update_dict)

        def _sync():
            matched = 0
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).update(set_data)
                    query = _apply_filters(query, filter_dict)
                    result = query.execute()
                    matched = len(result.data) if result.data else 0
                except Exception as e:
                    _record_missing_if_404(self._table, e)

            with _STORE_LOCK:
                tbl = _get_mem_table(self._table)
                mem_matched = False
                for doc in tbl:
                    if _doc_matches(doc, filter_dict):
                        doc.update(copy.deepcopy(set_data))
                        mem_matched = True

                if mem_matched or matched > 0:
                    _save_memory_store()
                    invalidate_table_cache(self._table)
                    return _WriteResult(matched=max(matched, 1), modified=max(matched, 1))

                if upsert:
                    combined = {}
                    for k, v in filter_dict.items():
                        if k != "_id" and not isinstance(v, dict):
                            combined[k] = v
                    combined.update(copy.deepcopy(set_data))
                    if self._table not in _MISSING_REMOTE_TABLES:
                        try:
                            self._client.table(self._table).insert(combined).execute()
                        except Exception as e:
                            _record_missing_if_404(self._table, e)
                    tbl.append(combined)
                    _save_memory_store()
                    invalidate_table_cache(self._table)
                    return _WriteResult(matched=0, modified=0, inserted=1, upserted=True)
            return _WriteResult(matched=0, modified=0)

        return await asyncio.to_thread(_sync)

    async def update_many(self, filter_dict: Dict, update_dict: Dict) -> _WriteResult:
        if "$set" in update_dict:
            set_data = _clean_doc(update_dict["$set"])
        else:
            set_data = _clean_doc(update_dict)

        def _sync():
            remote_count = 0
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).update(set_data)
                    query = _apply_filters(query, filter_dict)
                    result = query.execute()
                    remote_count = len(result.data) if result.data else 0
                except Exception as e:
                    _record_missing_if_404(self._table, e)

            mem_count = 0
            with _STORE_LOCK:
                tbl = _get_mem_table(self._table)
                for doc in tbl:
                    if _doc_matches(doc, filter_dict):
                        doc.update(copy.deepcopy(set_data))
                        mem_count += 1
                if mem_count > 0:
                    _save_memory_store()
            invalidate_table_cache(self._table)
            total = max(remote_count, mem_count)
            return _WriteResult(matched=total, modified=total)

        return await asyncio.to_thread(_sync)

    async def delete_one(self, filter_dict: Dict) -> _WriteResult:
        def _sync():
            count = 0
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).delete()
                    query = _apply_filters(query, filter_dict)
                    result = query.execute()
                    count = len(result.data) if result.data else 0
                except Exception as e:
                    _record_missing_if_404(self._table, e)

            with _STORE_LOCK:
                tbl = _get_mem_table(self._table)
                for i, doc in enumerate(tbl):
                    if _doc_matches(doc, filter_dict):
                        tbl.pop(i)
                        _save_memory_store()
                        invalidate_table_cache(self._table)
                        return _WriteResult(deleted=1)
            if count > 0:
                invalidate_table_cache(self._table)
            return _WriteResult(deleted=count)
        return await asyncio.to_thread(_sync)

    async def delete_many(self, filter_dict: Dict) -> _WriteResult:
        def _sync():
            count = 0
            if self._table not in _MISSING_REMOTE_TABLES:
                try:
                    query = self._client.table(self._table).delete()
                    if filter_dict:
                        query = _apply_filters(query, filter_dict)
                    else:
                        query = query.neq("id", "00000000-0000-0000-0000-000000000000")
                    result = query.execute()
                    count = len(result.data) if result.data else 0
                except Exception as e:
                    _record_missing_if_404(self._table, e)

            with _STORE_LOCK:
                tbl = _get_mem_table(self._table)
                before = len(tbl)
                _MEMORY_STORE[self._table] = [d for d in tbl if not _doc_matches(d, filter_dict)]
                _save_memory_store()
                invalidate_table_cache(self._table)
                deleted = max(count, before - len(_MEMORY_STORE[self._table]))
            return _WriteResult(deleted=deleted)
        return await asyncio.to_thread(_sync)

class SupabaseDB:
    def __init__(self, client: Client):
        self._client = client

    def __getattr__(self, name: str) -> SupabaseCollection:
        return SupabaseCollection(self._client, name)

def create_db(url: str = None, key: str = None) -> SupabaseDB:
    url = url or os.environ.get("SUPABASE_URL", "")
    key = key or os.environ.get("SUPABASE_SERVICE_KEY", "")
    if not url or not key:
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY must be set in backend/.env")
    client: Client = create_client(url, key)
    return SupabaseDB(client)
