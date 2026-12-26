----------------------------- MODULE IndexQueue -----------------------------
(***************************************************************************)
(* OPS-69 (#615). The chunk_index_queue outbox and the Qdrant reconciler   *)
(* of ADR-040 P1-c (SYS-293), at the scope of one sitemap, its chunks and  *)
(* its optional article.                                                   *)
(*                                                                         *)
(* Each Postgres writer below is one committed transaction, so one action: *)
(* the change and the enqueue its trigger or enqueue_chunks() makes commit *)
(* together. Each reconciler step is its own action, because in            *)
(* newscrawler/tools/index_reconciler.py it is its own DB transaction or   *)
(* Qdrant call: _fetch_queue_batch, _load_chunk_state, one upsert /        *)
(* set_payload / delete per chunk, _delete_queue_rows.                     *)
(*                                                                         *)
(* The boolean constants are facts about the code. check.py reads them     *)
(* from the code (see coverage.json) and never sets them by hand, except   *)
(* in the "fixed" and mutant runs that it labels as such.                  *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Chunks, Topics, Dates, Reconcilers, MaxClock,
    ChunkInsertEnqueues,    \* trg_chunks_enqueue_index INSERT, or enqueue_chunks() in save_chunks
    ChunkDeleteEnqueues,    \* trg_chunks_enqueue_index DELETE
    ArticleInsertEnqueues,  \* a trigger on INSERT INTO articles, or an enqueue in save_newsdetails
    ArticleDeleteEnqueues,  \* a trigger on DELETE FROM articles
    TopicUpdateEnqueues,    \* trg_articles_topic_enqueue_index
    PostedUpdateEnqueues,   \* trg_sitemaps_payload_enqueue_index (posted_at)
    TerminalChangeEnqueues, \* a trigger on sitemaps.crawl_status / fetch_failures
    ReenqueueAdvancesTs,    \* ON CONFLICT .. GREATEST(clock_timestamp(), enqueued_at + 1us)
    AckMatchesEnqueuedAt,   \* DELETE .. WHERE chunk_id = :id AND enqueued_at = :enqueued_at
    FetchBeforeLoad,        \* reconcile() reads the queue row before the chunk's state
    BackfillRuns,           \* run mode: IndexReconciler.backfill takes part (SYS-294; its script is gone, SYS-304)
    BackfillLocked,         \* every .backfill( caller runs holding .scheduled_crawl.lock
    BackfillLeavesQueue     \* IndexReconciler.backfill never reads or deletes chunk_index_queue rows

NoTopic == "no_article"
NoDate  == "no_date"
Absent  == [present |-> FALSE, topic |-> NoTopic, posted |-> NoDate]
Pt(t, d) == [present |-> TRUE, topic |-> t, posted |-> d]
NoFn == [c \in {} |-> 0]
NoView == [alive |-> FALSE, article |-> NoTopic, terminal |-> FALSE, posted |-> NoDate]

VARIABLES
    born, alive,      \* chunks rows: ever inserted (ids are never reused) / present now
    article,          \* NoTopic = no articles row, else articles.topic
    terminal,         \* sitemap rejected_filter or at SITEMAP_MAX_FETCH_FAILURES
    posted,           \* sitemaps.posted_at
    queue,            \* chunk_index_queue: chunk -> 0 (no row) or enqueued_at
    clock,            \* logical clock_timestamp()
    point,            \* Qdrant: chunk -> Absent or Pt(topic, posted)
    pc, batch, snap, todo,  \* per reconciler
    bpc, bread, bsnap, btodo \* the backfill: phase, chunks read, what it read, live chunks still to write

pgVars  == <<born, alive, article, terminal, posted>>
recVars == <<pc, batch, snap, todo>>
bfVars  == <<bpc, bread, bsnap, btodo>>
vars    == <<born, alive, article, terminal, posted, queue, clock, point, pc, batch, snap, todo,
             bpc, bread, bsnap, btodo>>

Queued == {c \in Chunks : queue[c] # 0}
Live   == {c \in Chunks : alive[c]}

\* What _load_chunk_state returns for c, and what the reconciler then makes Qdrant hold.
View(c)    == [alive |-> alive[c], article |-> article, terminal |-> terminal, posted |-> posted]
Desired(s) == IF ~s.alive \/ (s.article = NoTopic /\ s.terminal) THEN Absent   \* _is_terminal / row gone
              ELSE Pt(s.article, s.posted)

\* One transaction enqueues every chunk in S. With the GREATEST(.., +1us) guard a re-enqueue always
\* moves enqueued_at; without it (now() is the transaction's start) it may land on the value it had.
Enqueue(S) ==
    /\ clock' = clock + 1
    /\ \E keep \in SUBSET (IF ReenqueueAdvancesTs THEN {} ELSE S \cap Queued) :
          queue' = [c \in Chunks |-> IF c \in keep THEN queue[c]
                                     ELSE IF c \in S THEN clock + 1 ELSE queue[c]]

MaybeEnqueue(flag, S) == IF flag /\ S # {} THEN Enqueue(S) ELSE UNCHANGED <<queue, clock>>

Init ==
    /\ born = [c \in Chunks |-> FALSE]
    /\ alive = [c \in Chunks |-> FALSE]
    /\ article = NoTopic
    /\ terminal = FALSE
    /\ posted \in Dates
    /\ queue = [c \in Chunks |-> 0]
    /\ clock = 0
    /\ point = [c \in Chunks |-> Absent]
    /\ pc = [r \in Reconcilers |-> "idle"]
    /\ batch = [r \in Reconcilers |-> NoFn]
    /\ snap = [r \in Reconcilers |-> NoFn]
    /\ todo = [r \in Reconcilers |-> {}]
    /\ bpc = "idle"
    /\ bread = {}
    /\ bsnap = [c \in Chunks |-> NoView]
    /\ btodo = {}

(* ---- Postgres writers ------------------------------------------------- *)

\* save_chunk_data -> SQLAlchemyChunkDataSource.save_chunks (crawl), rechunk_stale_chunks.py
InsertChunk(c) ==
    /\ ~born[c] /\ ~terminal
    /\ born' = [born EXCEPT ![c] = TRUE]
    /\ alive' = [alive EXCEPT ![c] = TRUE]
    /\ MaybeEnqueue(ChunkInsertEnqueues, {c})
    /\ UNCHANGED <<article, terminal, posted, point, recVars, bfVars>>

\* discard_terminal_embeddings (SYS-54), store_repair, rechunk (old L2 rows), dedupe_chunks.py
DeleteChunk(c) ==
    /\ alive[c]
    /\ alive' = [alive EXCEPT ![c] = FALSE]
    /\ MaybeEnqueue(ChunkDeleteEnqueues, {c})
    /\ UNCHANGED <<born, article, terminal, posted, point, recVars, bfVars>>

\* SQLAlchemyArticleDataSource.save_newsdetails: INSERT .. ON CONFLICT (sitemap_id) DO NOTHING
InsertArticle(t) ==
    /\ article = NoTopic /\ ~terminal
    /\ article' = t
    /\ MaybeEnqueue(ArticleInsertEnqueues, Live)
    /\ UNCHANGED <<born, alive, terminal, posted, point, recVars, bfVars>>

\* requeue_cascaded_articles.py, settle_out_of_scope_links.py, dedupe_sitemap_links.py (the first
\* lets the crawl save the article again: InsertArticle)
DeleteArticle ==
    /\ article # NoTopic
    /\ article' = NoTopic
    /\ MaybeEnqueue(ArticleDeleteEnqueues, Live)
    /\ UNCHANGED <<born, alive, terminal, posted, point, recVars, bfVars>>

\* train_importance_probe.py --backfill and other topic re-labels
UpdateTopic(t) ==
    /\ article \notin {NoTopic, t}
    /\ article' = t
    /\ MaybeEnqueue(TopicUpdateEnqueues, Live)
    /\ UNCHANGED <<born, alive, terminal, posted, point, recVars, bfVars>>

\* a sitemap re-dated (SYS-29 / SYS-114 repairs)
UpdatePosted(d) ==
    /\ posted # d
    /\ posted' = d
    /\ MaybeEnqueue(PostedUpdateEnqueues, Live)
    /\ UNCHANGED <<born, alive, article, terminal, point, recVars, bfVars>>

\* mark_sitemaps_status('rejected_filter'), increment_fetch_failures reaching the cap
MarkTerminal ==
    /\ article = NoTopic /\ ~terminal
    /\ terminal' = TRUE
    /\ MaybeEnqueue(TerminalChangeEnqueues, Live)
    /\ UNCHANGED <<born, alive, article, posted, point, recVars, bfVars>>

\* reset_fetch_failures.py
ClearTerminal ==
    /\ terminal
    /\ terminal' = FALSE
    /\ MaybeEnqueue(TerminalChangeEnqueues, Live)
    /\ UNCHANGED <<born, alive, article, posted, point, recVars, bfVars>>

(* ---- The reconciler: IndexReconciler.reconcile ------------------------- *)

\* _fetch_queue_batch: rows for the crawl's chunk_ids, or the sweeper's oldest batch (any subset).
\* The backfill holds .scheduled_crawl.lock for its whole run, and so does every reconcile (RunLock /
\* reconcile_lock), so while it runs no reconcile starts.
BackfillHoldsLock == BackfillLocked /\ bpc = "running"

Fetch(r) ==
    /\ FetchBeforeLoad /\ pc[r] = "idle" /\ ~BackfillHoldsLock
    /\ \E S \in SUBSET Queued :
          /\ S # {}
          /\ batch' = [batch EXCEPT ![r] = [c \in S |-> queue[c]]]
    /\ pc' = [pc EXCEPT ![r] = "fetched"]
    /\ UNCHANGED <<pgVars, queue, clock, point, snap, todo, bfVars>>

\* _load_chunk_state for the fetched ids.
Load(r) ==
    /\ FetchBeforeLoad /\ pc[r] = "fetched"
    /\ snap' = [snap EXCEPT ![r] = [c \in DOMAIN batch[r] |-> View(c)]]
    /\ todo' = [todo EXCEPT ![r] = DOMAIN batch[r]]
    /\ pc' = [pc EXCEPT ![r] = "writing"]
    /\ UNCHANGED <<pgVars, queue, clock, point, batch, bfVars>>

\* Mutant order (FetchBeforeLoad = FALSE): state first, queue rows after.
LoadFirst(r) ==
    /\ ~FetchBeforeLoad /\ pc[r] = "idle" /\ ~BackfillHoldsLock
    /\ \E S \in SUBSET Chunks :
          /\ S # {}
          /\ snap' = [snap EXCEPT ![r] = [c \in S |-> View(c)]]
    /\ pc' = [pc EXCEPT ![r] = "loaded"]
    /\ UNCHANGED <<pgVars, queue, clock, point, batch, todo, bfVars>>

FetchAfter(r) ==
    /\ ~FetchBeforeLoad /\ pc[r] = "loaded"
    /\ LET S == DOMAIN snap[r] \cap Queued IN
         /\ batch' = [batch EXCEPT ![r] = [c \in S |-> queue[c]]]
         /\ todo' = [todo EXCEPT ![r] = S]
    /\ pc' = [pc EXCEPT ![r] = "writing"]
    /\ UNCHANGED <<pgVars, queue, clock, point, snap, bfVars>>

\* One upsert / set_payload / delete call, from the state it loaded.
Write(r) ==
    /\ pc[r] = "writing"
    /\ \E c \in todo[r] :
          /\ point' = [point EXCEPT ![c] = Desired(snap[r][c])]
          /\ todo' = [todo EXCEPT ![r] = @ \ {c}]
    /\ UNCHANGED <<pgVars, queue, clock, pc, batch, snap, bfVars>>

\* _delete_queue_rows for every row it handled.
Ack(r) ==
    /\ pc[r] = "writing" /\ todo[r] = {}
    /\ queue' = [c \in Chunks |->
                   IF c \in DOMAIN batch[r] /\ (~AckMatchesEnqueuedAt \/ queue[c] = batch[r][c])
                   THEN 0 ELSE queue[c]]
    /\ pc' = [pc EXCEPT ![r] = "idle"]
    /\ batch' = [batch EXCEPT ![r] = NoFn]
    /\ snap' = [snap EXCEPT ![r] = NoFn]
    /\ UNCHANGED <<pgVars, clock, point, todo, bfVars>>

\* ChunkSearchUnavailable / EncoderMismatchError / a killed process: rows stay queued, writes stay done.
Fail(r) ==
    /\ pc[r] # "idle"
    /\ pc' = [pc EXCEPT ![r] = "idle"]
    /\ batch' = [batch EXCEPT ![r] = NoFn]
    /\ snap' = [snap EXCEPT ![r] = NoFn]
    /\ todo' = [todo EXCEPT ![r] = {}]
    /\ UNCHANGED <<pgVars, queue, clock, point, bfVars>>

(* ---- The backfill: IndexReconciler.backfill (SYS-294; scripts/backfill_qdrant.py was deleted in SYS-304) ---- *)

\* A caller would hold `RunLock` and be refused while a reconcile holds the lock (no caller exists since SYS-304).
BackfillStart ==
    /\ BackfillRuns /\ bpc = "idle"
    /\ BackfillLocked => \A r \in Reconcilers : pc[r] = "idle"
    /\ bpc' = "running"
    /\ UNCHANGED <<pgVars, queue, clock, point, recVars, bread, bsnap, btodo>>

\* chunk_pages: one keyset page read; a live row (not is_terminal_chunk) is kept to write.
BackfillRead(c) ==
    /\ bpc = "running" /\ c \notin bread
    /\ bread' = bread \cup {c}
    /\ bsnap' = [bsnap EXCEPT ![c] = View(c)]
    /\ btodo' = IF Desired(View(c)).present THEN btodo \cup {c} ELSE btodo
    /\ UNCHANGED <<pgVars, queue, clock, point, recVars, bpc>>

\* IndexReconciler.backfill: one upsert from the row as read; the queue is left alone.
BackfillWrite(c) ==
    /\ bpc = "running" /\ c \in btodo
    /\ point' = [point EXCEPT ![c] = Desired(bsnap[c])]
    /\ btodo' = btodo \ {c}
    /\ queue' = IF BackfillLeavesQueue THEN queue ELSE [queue EXCEPT ![c] = 0]
    /\ UNCHANGED <<pgVars, clock, recVars, bpc, bread, bsnap>>

\* Finished, stopped at a crawl window (exit 3) or killed: the lock is released, writes stay done.
BackfillEnd ==
    /\ bpc = "running"
    /\ bpc' = "done"
    /\ btodo' = {}
    /\ UNCHANGED <<pgVars, queue, clock, point, recVars, bread, bsnap>>

Next ==
    \/ \E c \in Chunks : InsertChunk(c) \/ DeleteChunk(c)
    \/ \E t \in Topics : InsertArticle(t) \/ UpdateTopic(t)
    \/ DeleteArticle
    \/ \E d \in Dates : UpdatePosted(d)
    \/ MarkTerminal \/ ClearTerminal
    \/ \E r \in Reconcilers :
          Fetch(r) \/ Load(r) \/ LoadFirst(r) \/ FetchAfter(r) \/ Write(r) \/ Ack(r) \/ Fail(r)
    \/ BackfillStart \/ BackfillEnd
    \/ \E c \in Chunks : BackfillRead(c) \/ BackfillWrite(c)

Spec == Init /\ [][Next]_vars

ClockBound == clock <= MaxClock

(* ---- Properties: "a queue row means make Qdrant match Postgres" -------- *)
(* Each says: where Qdrant disagrees with what a reader relies on, a row is  *)
(* still queued, so the next reconcile repairs it. Readers drop a hit whose  *)
(* sitemap has no article (ADR-005), so article-less chunks are free.        *)

\* A deleted chunk's point is gone, or queued to go.
NoGhostPoints ==
    \A c \in Chunks : (~alive[c] /\ point[c].present) => queue[c] # 0

\* A chunk of a saved article is searchable, or queued to be.
NoMissingPoints ==
    \A c \in Chunks : (alive[c] /\ article # NoTopic /\ ~point[c].present) => queue[c] # 0

\* A searchable chunk carries its article's topic and date (the payload filters), or is queued.
PayloadMatches ==
    \A c \in Chunks : (alive[c] /\ article # NoTopic /\ point[c].present)
                         => (point[c] = Pt(article, posted) \/ queue[c] # 0)
=============================================================================
