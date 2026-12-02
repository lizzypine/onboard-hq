"""Explicit legacy records for unchanged SQL integrity/deletion boundary tests."""

from uuid import uuid4


def legacy_answer(conn, provider, version):
    run = conn.execute(
        """INSERT INTO qa_runs(request_id,provider_id,provider_type_id,provider_name,
        provider_type,jurisdiction,question,as_of,corpus_revision,embedding_space_id)
        SELECT %s,p.id,c.provider_type_id,p.name,%s,'HI','When is ADEX required?',
        '2026-11-23',s.revision,s.active_space_id FROM providers p
        JOIN checklist_templates c ON c.id=p.checklist_template_id
        CROSS JOIN knowledge_state s WHERE p.id=%s RETURNING id""",
        (uuid4(), provider.provider_type, provider.id),
    ).fetchone()[0]
    chunk = version["chunks"][0]
    conn.execute("INSERT INTO qa_run_topics VALUES (%s,'dental')", (run,))
    conn.execute("INSERT INTO qa_corpus_versions VALUES (%s,%s)", (run, version["id"]))
    conn.execute(
        """INSERT INTO qa_retrieved_chunks(run_id,chunk_id,version_id,keyword_rank,
        vector_rank,fused_rank,context_order) VALUES (%s,%s,%s,1,1,1,1)""",
        (run, chunk["id"], version["id"]),
    )
    conn.execute("INSERT INTO qa_claims VALUES (%s,1,'ADEX is required.')", (run,))
    conn.execute(
        """INSERT INTO qa_citations VALUES (%s,1,1,%s,1,%s,0,%s)""",
        (run, chunk["id"], chunk["text"], len(chunk["text"])),
    )
    conn.execute(
        """UPDATE qa_runs SET state='completed',outcome='supported',completed_at=now()
        WHERE id=%s""",
        (run,),
    )
    return run
