# Story Arc Edge Judging Guide (`story_arc_edge`, SYS-340 / ADR-053)

You are evaluating a directed chronological edge `Event A (earlier) -> Event B (later)` proposed for a multi-month Indonesian news Story Arc DAG.

## Labels

- **`same_arc`**: Event B is a genuine chronological continuation, follow-up, escalation, resolution, or direct consequence of the **same specific real-world saga, legal/corruption case, regulatory/legislative process, corporate action, or ongoing crisis** as Event A.
  - Examples of `same_arc`:
    - Investigation -> suspect naming -> detention -> indictment -> verdict for the **same suspect/case** (e.g., Hasto Kristiyanto / Harun Masiku case; Syahrul Yasin Limpo / Kementan case).
    - Policy/institution launch -> leadership appointment -> operational rollout / asset consolidation (e.g., Danantara launch -> direksi appointment -> BUMN consolidation).
    - Bill/regulation draft -> DPR committee debate -> enactment / MK judicial review of the **same RUU/UU/POJK**.
    - Corporate distress/audit -> OJK/BEI sanction or restructuring -> creditor vote / court ruling for the **same issuer**.
    - Ongoing diplomatic/trade negotiation -> counter-offer -> final agreement (e.g., Apple TKDN negotiation -> investment commitment -> iPhone ban lifted).
- **`different`**: Event A and Event B do **NOT** belong to the same ongoing saga. Always answer **`different`** for:
  1. **Cross-case enforcement / mega-hub collisions**: Two separate KPK, Kejagung, Polri, OJK, or BEI cases involving **different suspects, different companies, or different schemes**, even if both mention `KPK`, `Prabowo`, `korupsi`, or `tersangka`.
  2. **Recurring periodic recaps**: Routine daily/weekly market, price, weather, or schedule recaps (e.g., daily Harga Emas Antam, daily IHSG open/close, daily Kurs Rupiah, daily rekomendasi saham, BMKG weather forecasts).
  3. **Unrelated news about the same broad entity**: Two separate, unrelated stories involving the same large institution, company, or public figure (e.g., Pertamina promo vs Pertamina refinery fire; Prabowo foreign visit vs Prabowo inaugurating a bridge; OJK financial literacy event vs OJK revoking a BPR license).
  4. **Topic-only similarity without a shared concrete case/event**: General macro commentary or two unrelated events in the same sector.
- **`unsure`**: Use only if the headlines and leads genuinely lack enough information to decide.

## Output Format

Answer JSON only:
`{"label": "same_arc" | "different" | "unsure", "why": "<= 15 words"}`
