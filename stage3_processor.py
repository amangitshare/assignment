#!/usr/bin/env python3
"""
Stage 3: Accounting Engine & Final Report Generator
===================================================
Consumes the frozen, validated graph JSON database file, runs accounting 
reconciliation routines, and outputs the final regulatory prospectus timeline table.

Usage:
------
python stage3_processor.py verified_graph_ALPHA_TECH_SOLUTIONS_PRIVATE_LIMITED.json
"""

import sys
import json
import os
import re
from typing import List, Literal
from pydantic import BaseModel

class FinalTimelineRow(BaseModel):
    date_of_change: str
    meeting_type: str
    particulars: str
    from_capital: str
    to_capital: str
    row_status: Literal["RECONCILED", "FLAGGED_DISCREPANCY", "TIMELINE_GAP"]
    integrity_notes: str
    lineage: str

class EvolutionProcessor:
    @staticmethod
    def get_sort_key(date_str: str) -> List[int]:
        """Provides chronological numerical ordering keys for dates (DD/MM/YYYY)."""
        try:
            parts = date_str.split("/")
            if len(parts) == 3: 
                return [int(parts[2]), int(parts[1]), int(parts[0])]
        except: pass
        return [0, 0, 0]

    def build_table(self, graph: dict) -> List[FinalTimelineRow]:
        company = graph["company_name"]
        mappings = graph["user_mappings"]
        extractions = graph["raw_extractions"]

        # Invert lookup map dictionary to access data elements via mapped index tokens
        id_to_meta = {}
        idx = 1
        for name, data in extractions.items():
            id_to_meta[f"DOC-{idx:03d}"] = data
            idx += 1

        rows = []
        sorted_dates = sorted([d for d in mappings.keys() if d != "UNKNOWN_DATE"], key=self.get_sort_key)

        for date_str in sorted_dates:
            doc_ids = mappings[date_str]
            bundle = [id_to_meta[did] for did in doc_ids if did in id_to_meta]
            if not bundle: continue

            is_alteration = any(d["document_type"] in ["SH-7", "EGM_MINUTES", "BOARD_RESOLUTION"] for d in bundle)
            is_allotment = any(d["document_type"] == "PAS-3" for d in bundle)
            lineage_str = ", ".join([d["document_name"] for d in bundle])
            
            meeting = "EGM" if any(d["document_type"] == "EGM_MINUTES" for d in bundle) else "Board Meeting"
            if is_allotment and not is_alteration: 
                meeting = "Allotment Snapshot"

            warnings = []
            status = "RECONCILED"
            target_cap = None

            for doc in bundle:
                # Firewall Rule A: Cross-Company Information Leakage Inspection
                sanitized_comp = re.sub(r'[\\/*?:"<>|]', "", doc["company_name"]).strip().replace(" ", "_")
                if sanitized_comp != company:
                    status = "FLAGGED_DISCREPANCY"
                    warnings.append(f"CRITICAL ENTITY MISMATCH: Leakage identified inside document reference '{doc['document_name']}'.")

                # Firewall Rule B: Document Field Context Self-Contradiction Engine Checks
                if doc["resolution_block_capital"] and doc["explanatory_block_capital"]:
                    if doc["resolution_block_capital"] != doc["explanatory_block_capital"]:
                        status = "FLAGGED_DISCREPANCY"
                        warnings.append(f"INTERNAL NARRATIVE CONTRADICTION inside '{doc['document_name']}': Form input field indicates ₹{doc['resolution_block_capital']:,.2f} but background text details ₹{doc['explanatory_block_capital']:,.2f}.")

                # Firewall Rule C: Share-Class Breakdowns Mathematical Verification Checks
                for share in doc["shares_breakdown"]:
                    calculated_nominal = share["number_of_shares"] * share["face_value"]
                    if abs(calculated_nominal - share["total_nominal_value"]) > 0.05:
                        status = "FLAGGED_DISCREPANCY"
                        warnings.append(f"MATH DISCREPANCY FAULT inside '{doc['document_name']}': Share Class breakdown mismatch. {share['number_of_shares']:,} shares @ face value ₹{share['face_value']} does not evaluate to listed nominal value total of ₹{share['total_nominal_value']:,.2f}.")

                if doc["document_type"] == "SH-7":
                    target_cap = doc["resolution_block_capital"]
                elif not target_cap:
                    target_cap = doc["resolution_block_capital"] or doc["explanatory_block_capital"]

            # Firewall Rule D: Inter-Document Cross-Verification Check within Same Bundle Date Cluster
            unique_caps = {d["resolution_block_capital"] for d in bundle if d["resolution_block_capital"]}
            if len(unique_caps) > 1:
                status = "FLAGGED_DISCREPANCY"
                warnings.append(f"CROSS-DOCUMENT PARALLEL MISMATCH: Multiple conflicting totals uncovered inside the same event cluster date loop. Found: {list(unique_caps)}")

            if status == "FLAGGED_DISCREPANCY":
                to_cap_str = "FLAGGED_UNKNOWN"
                notes = " | ".join(warnings)
            else:
                to_cap_str = f"₹ {target_cap:,.2f}" if target_cap else "Unchanged"
                notes = "All regulatory filings matched and reconciled successfully with 100% precision."

            rows.append(FinalTimelineRow(
                date_of_change=date_str, meeting_type=meeting,
                particulars="Alteration of Authorised Share Capital" if is_alteration else "Allotment Verification Logs",
                from_capital="Pending computation loop sequential execution pass", to_capital=to_cap_str,
                row_status=status, integrity_notes=notes, lineage=lineage_str
            ))

        # Dynamic continuous history tracking calculation lookback loop
        for i in range(len(rows)):
            if i == 0:
                rows[i].from_capital = "Initial Baseline State"
            else:
                prev_to = rows[i - 1].to_capital
                if prev_to == "FLAGGED_UNKNOWN":
                    rows[i].from_capital = "FLAGGED_UNKNOWN_SEQUENCE_BREAK"
                    if rows[i].row_status == "RECONCILED":
                        rows[i].row_status = "TIMELINE_GAP"
                        rows[i].integrity_notes = "Timeline sequence broken due to preceding data gaps or structural errors."
                else:
                    rows[i].from_capital = prev_to

        return rows

if __name__ == "__main__":
    if len(sys.argv) < 2 or not sys.argv[1].endswith(".json"):
        print("❌ Usage Error: python stage3_processor.py verified_graph_ALPHA_TECH_SOLUTIONS_PRIVATE_LIMITED.json")
        sys.exit(1)

    json_filepath = sys.argv[1]
    if not os.path.exists(json_filepath):
        print(f"❌ Error: Targeted verified graph exchange file doesn't exist: {json_filepath}")
        sys.exit(1)

    with open(json_filepath, "r", encoding="utf-8") as f:
        graph_data = json.load(f)

    proc = EvolutionProcessor()
    rows = proc.build_table(graph_data)

    # Render table output results layout structure format
    table_md = (
        "| Date of Change | Meeting Type | Transaction Description | From Capital State | To Capital State | Row Status | Data Integrity Warning Logs | Source Data Lineage |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    )
    for r in rows:
        table_md += f"| {r.date_of_change} | {r.meeting_type} | {r.particulars} | {r.from_capital} | **{r.to_capital}** | `{r.row_status}` | {r.integrity_notes} | *{r.lineage}* |\n"

    print("\n📈 FINAL COMPLIANCE AUTHORISED CAPITAL RECONCILIATION TABLE\n" + "="*75)
    print(table_md)

    rep_name = f"DRHP_Capital_Structure_{graph_data['company_name']}.md"
    with open(rep_name, "w", encoding="utf-8") as f:
        f.write(f"# 📊 DRHP COMPLIANCE RECONCILIATION REPORT: {graph_data['company_name'].replace('_', ' ')}\n\n")
        f.write(graph_data["diff_report"] + "\n\n## 📜 CHRONOLOGICAL EVOLUTION TIMELINE\n" + table_md)

    print(f"✅ [STAGE 3 SUCCESS] Financial timeline compilation finish. Final report written to: '{rep_name}'\n")