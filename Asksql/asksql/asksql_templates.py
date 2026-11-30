"""
Cerebro / Jarvis Project
File: asksql_templates.py
Description: Campaign DB diagnostic SQL templates derived from:
             "Essential On-Call Database Tips" (Adobe Campaign Internal Guide)
             Covers all on-call scenarios: space, workflows, deliveries, blocking, SMS, vacuum.
             SQL pre-wrapped in double quotes to match rds_bloat_check_utils.Utils.exec_sql() contract.
"""

# ─────────────────────────────────────────────────────────────────────────────
# QUERY TEMPLATES
# Key   : intent name (must match INTENT_KEYWORDS below)
# Value : SQL string pre-wrapped in double-quotes for psql CLI compatibility
# Source: Adobe Campaign "Essential On-Call Database Tips" guide
# ─────────────────────────────────────────────────────────────────────────────

QUERY_TEMPLATES = {

    # ── 1. RUNNING / LONG-RUNNING QUERIES ─────────────────────────────────────
    # Source: PDF §1.8.3 "running_sql_processes_aws" + §1.3.12 "running processes sql"
    "long_running": (
        '"SELECT pid, client_addr, application_name, '
        'now()-query_start AS hhmm_running, state, wait_event_type, wait_event, '
        'substring(query from 1 for 100) AS query_preview '
        'FROM pg_stat_activity '
        "WHERE state NOT LIKE '%idle%' "
        'AND query_start IS NOT NULL '
        'ORDER BY hhmm_running DESC LIMIT 20;"'
    ),

    # ── 2. IDLE / STUCK TRANSACTIONS ──────────────────────────────────────────
    # Source: PDF §1.6 connection monitoring + pg_stat_activity patterns
    "idle_queries": (
        '"SELECT pid, usename, datname, state, wait_event_type, '
        'extract(epoch from (now() - state_change))::int AS idle_seconds, '
        'left(query, 100) AS query_preview '
        'FROM pg_stat_activity '
        "WHERE state = 'idle in transaction' "
        'ORDER BY idle_seconds DESC;"'
    ),

    # ── 3. BLOCKING / LOCKING QUERIES ─────────────────────────────────────────
    # Source: PDF §1.7.1 "Blocking on" query (pg 9.6+ version using pg_blocking_pids)
    "locking_queries": (
        '"SELECT activity.pid, activity.usename AS blocked_user, '
        'substring(activity.query from 1 for 100) AS blocked_query, '
        'blocking.pid AS blocking_pid, '
        'substring(blocking.query from 1 for 100) AS blocking_query, '
        'now() - activity.query_start AS blocked_duration '
        'FROM pg_stat_activity AS activity '
        'JOIN pg_stat_activity AS blocking '
        'ON blocking.pid = ANY(pg_blocking_pids(activity.pid));"'
    ),

    # ── 3b. BLOCKING QUERIES (PG 9.2 COMPATIBLE) ──────────────────────────────
    # Source: PDF §1.7.2.2 "postgres 9.2 and above blocking statement SQL"
    "locking_queries_92": (
        '"SELECT bl.pid AS blocked_pid, a.usename AS blocked_user, '
        'ka.query AS blocking_statement, now() - ka.query_start AS blocking_duration, '
        'kl.pid AS blocking_pid, ka.usename AS blocking_user, '
        'a.query AS blocked_statement, now() - a.query_start AS blocked_duration '
        'FROM pg_catalog.pg_locks bl '
        'JOIN pg_catalog.pg_stat_activity a ON a.pid = bl.pid '
        'JOIN pg_catalog.pg_locks kl ON kl.transactionid = bl.transactionid AND kl.pid != bl.pid '
        'JOIN pg_catalog.pg_stat_activity ka ON ka.pid = kl.pid '
        'WHERE NOT bl.GRANTED;"'
    ),

    # ── 4. IOPS / CACHE HIT RATIO ─────────────────────────────────────────────
    # Source: Standard pg_statio_user_tables (referenced throughout PDF)
    "iops": (
        '"SELECT relname AS table_name, heap_blks_read, heap_blks_hit, '
        'idx_blks_read, idx_blks_hit, '
        'CASE WHEN (heap_blks_hit + heap_blks_read) = 0 THEN 0 '
        'ELSE round(100.0 * heap_blks_hit / (heap_blks_hit + heap_blks_read), 2) '
        'END AS cache_hit_ratio '
        'FROM pg_statio_user_tables '
        'ORDER BY heap_blks_read DESC LIMIT 20;"'
    ),

    # ── 5. TEMP FILE USAGE (AWS RDS) ──────────────────────────────────────────
    # Source: PDF §1.3.3 "postgres temp (/pgsql_tmp) usage in AWS RDS"
    "temp_files": (
        '"SELECT temp_files AS num_temp_files, '
        'temp_bytes/1024/1024/1024 AS temp_size_gb '
        'FROM pg_stat_database '
        'WHERE datname=current_database();"'
    ),

    # ── 6. DATABASE SIZE ───────────────────────────────────────────────────────
    # Source: PDF §1.8.1 "psql \\l+" pattern adapted to SQL
    "db_size": (
        '"SELECT datname AS database, '
        'pg_size_pretty(pg_database_size(datname)) AS size, '
        'pg_database_size(datname) AS size_bytes '
        'FROM pg_database ORDER BY size_bytes DESC;"'
    ),

    # ── 7. TABLE + INDEX SIZES (uv2Space pattern) ─────────────────────────────
    # Source: PDF §1.3.5 "sugb script" + §1.3.4 uv2Space view
    # Equivalent to the uv2Space view query without requiring the view to be installed
    "table_size": (
        '"SELECT (\'\"\' || table_schema || \'\".\"\' || table_name || \'\"\') AS tablename, '
        'pg_table_size((\'\"\' || table_schema || \'\".\"\' || table_name || \'"\')::regclass) AS full_size, '
        'pg_size_pretty(pg_table_size((\'\"\' || table_schema || \'\".\"\' || table_name || \'\"\')::regclass)) AS table_size, '
        'pg_size_pretty(pg_indexes_size((\'\"\' || table_schema || \'\".\"\' || table_name || \'\"\')::regclass)) AS index_size, '
        'pg_size_pretty(pg_total_relation_size((\'\"\' || table_schema || \'\".\"\' || table_name || \'\"\')::regclass)) AS total_size '
        'FROM information_schema.tables '
        "WHERE table_schema = 'public' "
        "AND table_name NOT LIKE 'wkf%' AND table_name NOT LIKE 'wkdlv%' "
        'ORDER BY full_size DESC LIMIT 20;"'
    ),

    # ── 8. TABLE USAGE / VACUUM STATUS ────────────────────────────────────────
    # Source: PDF §1.3.14 bloat context + pg_stat_user_tables standard
    "table_usage": (
        '"SELECT schemaname, relname AS table_name, '
        'n_live_tup AS live_rows, n_dead_tup AS dead_rows, '
        'last_vacuum, last_autovacuum, last_analyze, last_autoanalyze, '
        'n_mod_since_analyze, seq_scan, idx_scan '
        'FROM pg_stat_user_tables '
        'ORDER BY n_live_tup DESC LIMIT 30;"'
    ),

    # ── 9. VACUUM PROGRESS (PG 9.6+) ──────────────────────────────────────────
    # Source: PDF §1.3.15 "postgres vacuum status (9.6+ only)"
    "vacuum_progress": (
        '"SELECT pid, relid::regclass AS table, '
        'CASE WHEN phase=\'initializing\' THEN \'Step 1 of 7: initializing\' '
        'WHEN phase=\'scanning heap\' THEN \'Step 2 of 7: scanning heap\' '
        'WHEN phase=\'vacuuming indexes\' THEN \'Step 3 of 7: vacuuming indexes\' '
        'WHEN phase=\'vacuuming heap\' THEN \'Step 4 of 7: vacuuming heap\' '
        'WHEN phase=\'cleaning up indexes\' THEN \'Step 5 of 7: cleaning up indexes\' '
        'WHEN phase=\'truncating heap\' THEN \'Step 6 of 7: truncating heap\' '
        'WHEN phase=\'performing final cleanup\' THEN \'Step 7 of 7: final cleanup\' '
        'ELSE phase END AS phase, '
        'heap_blks_total, heap_blks_scanned, heap_blks_vacuumed, '
        'index_vacuum_count, max_dead_tuples, num_dead_tuples '
        'FROM pg_stat_progress_vacuum;"'
    ),

    # ── 10. ACTIVE CONNECTIONS SUMMARY ────────────────────────────────────────
    # Source: PDF §1.6 "Watch number of backend postgres connections"
    "connections": (
        '"SELECT datname AS database, usename AS user, state, wait_event_type, '
        'count(*) AS connection_count '
        'FROM pg_stat_activity '
        'GROUP BY datname, usename, state, wait_event_type '
        'ORDER BY connection_count DESC;"'
    ),

    # ── 11. TOTAL CONNECTION COUNT ─────────────────────────────────────────────
    # Source: PDF §1.6 "watch -n2 psql -t -c SELECT sum(numbackends)"
    "connection_count": (
        '"SELECT sum(numbackends) AS total_connections, '
        'max(numbackends) AS max_on_single_db '
        'FROM pg_stat_database;"'
    ),

    # ── 12. DATA RETENTION SETTINGS ───────────────────────────────────────────
    # Source: PDF §1.3.6 "pgpurgedelay" script — exact query from the PDF
    "data_retention": (
        '"SELECT sname, '
        'sstringvalue || \' (\' || CASE WHEN sstringvalue::INT = 0 THEN 0 '
        'WHEN sstringvalue::INT > 0 THEN sstringvalue::INT/60/60/24 END || \' Days)\' AS legacy, '
        'ddoublevalue || \'(\' || CASE WHEN ddoublevalue = 0 THEN 0 '
        'WHEN ddoublevalue > 0 THEN ddoublevalue/60/60/24 END || \' Days)\' AS retention, '
        'ilongvalue || \'(\' || CASE WHEN ilongvalue = 0 THEN 0 '
        'WHEN ilongvalue > 0 THEN ilongvalue/60/60/24 END || \' Days)\' AS misc '
        'FROM xtkoption '
        'WHERE sname LIKE \'%urgeDelay%\' OR sname LIKE \'%xpiration%\' '
        'OR upper(sname) LIKE \'%STR_NMSOPTION_JOB_PURGEDELAY%\' '
        'OR sname = \'NmsCleanup_LocationServicesDelay\' '
        'ORDER BY sstringvalue DESC, ddoublevalue DESC;"'
    ),

    # ── 13. WORKFLOW ANALYSIS (all states) ────────────────────────────────────
    # Source: PDF §1.3.9 "wfanalysis" — handles negative iworkflowid (build 8770+)
    "workflow_analysis": (
        '"SELECT tsprocess AS lastprocessing, tsnextprocessing, '
        'W0.iworkflowid, '
        'CASE WHEN W0.iworkflowid < 0 THEN iworkflowid+4294967296 ELSE W0.iworkflowid END AS wkftablesuffix, '
        'CASE WHEN W0.istatus=1 THEN \'Started\' '
        'WHEN W0.istatus=3 THEN \'Paused\' '
        'WHEN W0.istatus=0 THEN \'Waiting on Scheduler\' '
        'WHEN W0.istatus=4 THEN \'Stop in Progress\' '
        'WHEN W0.istatus=5 THEN \'Finished\' '
        'ELSE to_char(W0.istatus,\'999\') END AS status, '
        'W0.sinternalname, W0.slabel '
        'FROM xtkworkflow W0 '
        'WHERE W0.istatus IN (1,3,4) '
        'ORDER BY lastprocessing DESC LIMIT 50;"'
    ),

    # ── 14. PAUSED WORKFLOWS HOLDING DISK SPACE ───────────────────────────────
    # Source: PDF §1.3.11 "wfpaused" script — paused workflows > 30 days old
    # Note: requires uvSpace view. Falls back gracefully if not installed.
    "paused_workflows": (
        '"SELECT W0.sinternalname, W0.iworkflowid, W0.slabel, '
        'CASE WHEN W0.istatus=3 THEN \'Paused\' '
        'WHEN W0.istatus=5 THEN \'Finished\' END AS status, '
        'W0.tslaststart '
        'FROM xtkworkflow W0 '
        'WHERE W0.istatus IN (3,5) '
        'AND W0.tslaststart < (now() - interval \'30 days\') '
        'ORDER BY W0.tslaststart ASC LIMIT 30;"'
    ),

    # ── 15. KEEP INTERIM RESULTS FLAGS ────────────────────────────────────────
    # Source: PDF §1.3.8.1 "Keep Results Queries" — should return 0s in production
    "keep_results_check": (
        '"SELECT \'xtkworkflowevent\' AS source, count(*) AS count_keep_results '
        'FROM xtkworkflowevent WHERE ikeepresult=1 '
        'UNION ALL '
        'SELECT \'xtkworkflow\' AS source, count(*) AS count_keep_results '
        'FROM xtkworkflow WHERE mdata LIKE \'%keepResult=\"true%\';"'
    ),

    # ── 16. WORKFLOW TABLE SIZE SUMMARY ───────────────────────────────────────
    # Source: PDF §1.3.10 "wfgrpdlv macro" — wkf/grp/wkdlv/nms/xtk/cus breakdown
    # Uses pg_tables (native, no view required)
    "workflow_table_sizes": (
        '"SELECT substring(tablename from 1 for 3) AS tabletype, '
        'count(*) AS total_tables '
        'FROM pg_tables '
        'WHERE schemaname = \'public\' '
        'AND (tablename LIKE \'wkf%\' OR tablename LIKE \'grp%\' OR tablename LIKE \'lis%\' '
        'OR tablename LIKE \'wkd%\' OR tablename LIKE \'nms%\' '
        'OR tablename LIKE \'xtk%\' OR tablename LIKE \'cus%\') '
        'GROUP BY tabletype ORDER BY total_tables DESC;"'
    ),

    # ── 17. DELIVERY LIST (last 3 days) ───────────────────────────────────────
    # Source: PDF §1.4.1 "dlvls" script — v7 delivery list with state decoding
    "delivery_list": (
        '"SELECT ideliveryid, substring(W0.slabel from 1 for 50) AS label, '
        'substring(sinternalname from 1 for 20) AS name, '
        'to_char(W0.tsstart, \'MM/DD/YYYY HH12:MI:SS AM\') AS start, '
        'to_char(W0.tsnextpass, \'MM/DD/YYYY HH12:MI:SS AM\') AS scheduled, '
        'itodeliver AS tosend, iprocessed AS processed, isuccess AS success, '
        'CASE WHEN itodeliver=0 THEN 0.00 ELSE trunc(isuccess/itodeliver::numeric,2) END AS ratio, '
        'iunreachable AS unreach, '
        'CASE WHEN W0.istate=55 THEN \'In Progress\' '
        'WHEN W0.istate=61 THEN \'Retry Pending\' '
        'WHEN W0.istate=62 THEN \'Retry in Progress\' '
        'WHEN W0.istate=51 THEN \'Start Pending\' '
        'WHEN W0.istate=75 THEN \'Paused\' '
        'WHEN W0.istate=85 THEN \'Stopped\' '
        'WHEN W0.istate=87 THEN \'Failed\' '
        'WHEN W0.istate=95 THEN \'Finished\' '
        'ELSE to_char(W0.istate,\'999\') END AS state '
        'FROM nmsdelivery W0 '
        'WHERE istate NOT IN (0,37) '
        'AND W0.tsstart IS NOT NULL '
        'AND W0.tsstart > now()-interval \'3 days\' '
        'ORDER BY W0.tslastmodified DESC, W0.istate ASC LIMIT 30;"'
    ),

    # ── 18. FAILED DELIVERIES SIZE ────────────────────────────────────────────
    # Source: PDF §1.4.2 "delivery query #1" — aggregate failed delivery wkdlv% sizes
    # Adapted: uses pg_tables count instead of uvSpace (no view dependency)
    "failed_deliveries": (
        '"SELECT W0.sinternalname, W0.slabel, W0.istate, '
        'W0.tscreated, W0.tslastmodified, '
        'count(*) AS delivery_count '
        'FROM nmsdelivery W0 '
        'WHERE W0.istate=37 AND W0.iismodel=0 '
        'AND W0.tscreated < now()-interval \'5 days\' '
        'GROUP BY W0.sinternalname, W0.slabel, W0.istate, W0.tscreated, W0.tslastmodified '
        'ORDER BY W0.tscreated DESC LIMIT 20;"'
    ),

    # ── 19. PROJECTED / UPCOMING DELIVERIES ───────────────────────────────────
    # Source: PDF §1.10 "Appendix C - Projected Deliveries Query"
    "upcoming_deliveries": (
        '"SELECT CASE WHEN X0.sname IS NOT NULL THEN X0.sname ELSE X0.semail END AS operator, '
        'd0.sipaffinity AS affinity, '
        'to_char(d0.tsstart, \'MM/DD/YYYY HH12:MI:SS AM\') AS start, '
        'to_char(d0.tsnextpass, \'MM/DD/YYYY HH12:MI:SS AM\') AS scheduled, '
        'substring(d0.slabel from 1 for 50) AS label, '
        'd0.itodeliver AS tosend, d0.imaxretry AS retries '
        'FROM nmsdelivery d0 '
        'LEFT JOIN xtkoperator X0 ON (d0.icreatedbyid = X0.ioperatorid) '
        'WHERE d0.tsnextpass > now() + interval \'12 hours\' '
        'ORDER BY d0.tsstart ASC, d0.sipaffinity DESC LIMIT 20;"'
    ),

    # ── 20. SMS INTERNAL PROCESSING TIME ──────────────────────────────────────
    # Source: PDF §1.9.1.9 "min/max/avg internal processing time over past 24 hours"
    "sms_processing_time": (
        '"SELECT count(*) AS total_sms, '
        'min(date_trunc(\'second\',tsprocessed) - date_trunc(\'second\',tscreated)) AS sms_min, '
        'max(date_trunc(\'second\',tsprocessed) - date_trunc(\'second\',tscreated)) AS sms_max, '
        'avg(date_trunc(\'second\',tsprocessed) - date_trunc(\'second\',tscreated)) AS sms_avg '
        'FROM nmsrtevent '
        'WHERE smobilephone IS NOT NULL '
        'AND tscreated > now() - interval \'24 hours\';"'
    ),

    # ── 21. SMS STATUS BREAKDOWN ──────────────────────────────────────────────
    # Source: PDF §1.9.1.6 "stats for SMS RT event statuses"
    "sms_status": (
        '"SELECT CASE WHEN istatus IN (0,1,2) THEN \'Sent\' '
        'WHEN istatus=12 THEN \'Delivery error\' '
        'WHEN istatus=11 THEN \'Ignored by the delivery\' '
        'ELSE to_char(istatus,\'999\') END AS status, count(*) AS count '
        'FROM nmsrtevent '
        'WHERE smobilephone IS NOT NULL '
        'GROUP BY 1 ORDER BY 2 DESC;"'
    ),

    # ── 22. IDENTIFY WORKFLOW FROM PID ────────────────────────────────────────
    # Source: PDF §1.3.12 "id2wf" script — resolve wkf table name to workflow name
    "workflow_from_pid": (
        '"SELECT pid, client_addr, application_name, '
        'now()-query_start AS hhmm_running, '
        'substring(query from 1 for 120) AS query_preview '
        'FROM pg_stat_activity '
        "WHERE state NOT LIKE '%idle%' "
        "AND query LIKE '%wkf%' "
        'ORDER BY hhmm_running DESC LIMIT 10;"'
    ),

    # ── 23. SMS EXTERNAL ACCOUNT CHANGES ──────────────────────────────────────
    # Source: PDF §1.9.1.1 "Who created and last modified an SMS account?"
    "sms_account_history": (
        '"SELECT '
        '(SELECT X1.sname FROM xtkoperator X1 WHERE N0.icreatedbyid = X1.ioperatorid) AS created_by, '
        '(SELECT X1.sname FROM xtkoperator X1 WHERE N0.imodifiedbyid = X1.ioperatorid) AS last_modified_by, '
        'N0.slabel AS external_account, date(N0.tslastmodified) AS last_modified_date '
        'FROM nmsextaccount N0 '
        'LEFT JOIN xtkoperator X0 ON (N0.icreatedbyid=X0.ioperatorid) '
        'ORDER BY last_modified_date DESC LIMIT 10;"'
    ),

    # ── 24. BUFFER / LOCK WAITS ────────────────────────────────────────────────
    # Source: Combines pg_stat_activity wait events (referenced PDF §1.7 blocking patterns)
    "buffer_locks": (
        '"SELECT pid, client_addr, datname, '
        'extract(epoch from (now() - query_start))::int AS running_secs, '
        'left(query, 80) AS query_preview, '
        'wait_event, wait_event_type '
        'FROM pg_stat_activity '
        "WHERE state NOT LIKE '%idle%' "
        "AND wait_event_type IN ('Lock', 'LWLock', 'BufferIO');"
        '"'
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# INTENT KEYWORDS
# Maps natural language phrases to template keys above
# ─────────────────────────────────────────────────────────────────────────────

INTENT_KEYWORDS = {
    "long_running":         ["long running", "slow query", "slow queries", "running long",
                             "long queries", "taking too long", "hung query", "slow",
                             "running processes", "active queries"],
    "idle_queries":         ["idle", "stuck transaction", "idle in transaction",
                             "open transaction", "stale connection"],
    "locking_queries":      ["blocking", "deadlock", "blocked query",
                             "waiting query", "lock wait", "lock monitoring",
                             "pg_blocking_pids", "blocking statements"],
    "iops":                 ["iops", "disk reads", "disk writes", "io stats",
                             "block reads", "cache hit", "buffer hit"],
    "temp_files":           ["temp file", "temporary file", "pgsql_tmp", "temp space",
                             "temp usage", "disk temp"],
    "db_size":              ["database size", "db size", "how big", "storage",
                             "disk space", "size of database"],
    "table_size":           ["table size", "largest table", "biggest table",
                             "table storage", "index size", "uv2space"],
    "table_usage":          ["table usage", "vacuum", "dead tuples", "live tuples",
                             "dead rows", "bloat", "autovacuum", "last vacuum"],
    "vacuum_progress":      ["vacuum progress", "vacuum status", "vacuum running", "vacuum stage",
                             "pg_stat_progress", "vacuum stage"],
    "connections":          ["connections", "active connections", "connection count",
                             "who is connected", "connection pool", "numbackends"],
    "connection_count":     ["total connections", "how many connections",
                             "connection limit", "max connections"],
    "data_retention":       ["retention", "purge delay", "data retention",
                             "broadlog purge", "tracking purge", "cleanup delay"],
    "workflow_analysis":    ["workflow analysis", "workflow status", "all workflows",
                             "paused started", "workflow state", "wfanalysis"],
    "paused_workflows":     ["paused workflow", "paused wkf", "workflow paused",
                             "old paused", "workflows holding space"],
    "keep_results_check":   ["keep results", "keep interim", "ikeepresult",
                             "keepresult", "keep result flag"],
    "workflow_table_sizes": ["workflow tables", "wkf tables", "grp tables",
                             "wkdlv tables", "wfgrpdlv", "workflow disk"],
    "delivery_list":        ["delivery list", "list deliveries", "show deliveries",
                             "delivery status", "dlvls", "active deliveries"],
    "failed_deliveries":    ["failed delivery", "failed deliveries", "delivery failed",
                             "istate=37", "wkdlv space", "delivery tables"],
    "upcoming_deliveries":  ["upcoming delivery", "projected delivery", "scheduled delivery",
                             "next delivery", "delivery schedule"],
    "sms_processing_time":  ["sms processing", "sms time", "sms performance",
                             "internal processing time", "sms latency"],
    "sms_status":           ["sms status", "sms sent", "sms error", "sms delivery",
                             "nmsrtevent status", "sms stats"],
    "workflow_from_pid":    ["workflow from pid", "which workflow", "find workflow",
                             "workflow name from", "id2wf", "wkf from pid"],
    "sms_account_history":  ["sms account", "external account", "who changed sms",
                             "sms modified", "nmsextaccount"],
    "buffer_locks":         ["buffer lock", "buffer io", "lwlock", "buffer wait",
                             "bufferio", "lock wait"],
}
