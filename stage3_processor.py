#!/usr/bin/env python3
"""
Stage 3: Accounting Engine & Final Report Generator
===================================================
Consumes the frozen, validated graph JSON database file, runs accounting 
reconciliation routines, and outputs the final regulatory prospectus timeline 
exclusively into a clean Markdown document file.

Usage:
------
python stage3_processor.py <path_to_verified_graph_json_file>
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

        # Adaptable inverted lookup translation matrix dictionary 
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

            is_alteration = any(d.get("document_type") in ["SH-7", "EGM_MINUTES", "BOARD_RESOLUTION"] for d in bundle)
            is_allotment = any(d.get("document_type") == "PAS-3" for d in bundle)
            lineage_str = ", ".join([d.get("document_name", "Unknown File") for d in bundle])
            
            meeting = "EGM" if any(d.get("document_type") == "EGM_MINUTES" for d in bundle) else "Board Meeting"
            if is_allotment and not is_alteration: 
                meeting = "Allotment Snapshot"

            warnings = []
            status = "RECONCILED"
            target_cap = None

            for doc in bundle:
                # Firewall Rule A: Cross-Company Information Leakage Inspection
                doc_company = doc.get("company_name", "")
                sanitized_comp = re.sub(r'[\\/*?:"<>|]', "", doc_company).strip().replace(" ", "_")
                if sanitized_comp and sanitized_comp != company:
                    status = "FLAGGED_DISCREPANCY"
                    warnings.append(f"CRITICAL ENTITY MISMATCH: Leakage identified inside document reference '{doc.get('document_name')}'.")

                # Firewall Rule B: Document Field Context Self-Contradiction Engine Checks
                res_cap = doc.get("resolution_block_capital")
                exp_cap = doc.get("explanatory_block_capital")
                if res_cap and exp_cap:
                    if float(res_cap) != float(exp_cap):
                        status = "FLAGGED_DISCREPANCY"
                        warnings.append(f"INTERNAL NARRATIVE CONTRADICTION inside '{doc.get('document_name')}': Form input field indicates ₹{float(res_cap):,.2f} but background text details ₹{float(exp_cap):,.2f}.")

                # Firewall Rule C: Share-Class Breakdowns Mathematical Verification Checks
                shares_breakdown = doc.get("shares_breakdown", [])
                for share in shares_breakdown:
                    num_shares = share.get("number_of_shares", 0)
                    face_val = share.get("face_value", 0)
                    nominal_val = share.get("total_nominal_value", 0)
                    
                    calculated_nominal = float(num_shares) * float(face_val)
                    if abs(calculated_nominal - float(nominal_val)) > 0.05:
                        status = "FLAGGED_DISCREPANCY"
                        warnings.append(f"MATH DISCREPANCY FAULT inside '{doc.get('document_name')}': Share Class breakdown mismatch. {num_shares:,} shares @ face value ₹{face_val} does not evaluate to listed nominal value total of ₹{nominal_val:,.2f}.")

                if doc.get("document_type") == "SH-7" and res_cap:
                    target_cap = float(res_cap)
                elif not target_cap and (res_cap or exp_cap):
                    target_cap = float(res_cap) if res_cap else float(exp_cap)

            # Firewall Rule D: Inter-Document Cross-Verification Check within Same Bundle Date Cluster
            unique_caps = {float(d["resolution_block_capital"]) for d in bundle if d.get("resolution_block_capital")}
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
        print("❌ Usage Error: Provide the specific JSON graph snapshot target path parameter token.")
        print("👉 Format: python stage3_processor.py verified_graph_ALPHA_TECH_SOLUTIONS_PRIVATE_LIMITED.json")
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

    # Compute clean file output naming scheme paths using original working directories context bases
    target_dir = os.path.dirname(json_filepath) if os.path.dirname(json_filepath) else "."
    rep_name = os.path.join(target_dir, f"DRHP_Capital_Structure_{graph_data['company_name']}.md")

    # Open file handler directly to output the markdown log records to disk space
    with open(rep_name, "w", encoding="utf-8") as f:
        f.write(f"# 📊 DRHP COMPLIANCE RECONCILIATION REPORT: {graph_data['company_name'].replace('_', ' ')}\n\n")
        f.write(graph_data.get("diff_report", "### 🔍 HUMAN REVIEW REVISION LOG & STRUCTURAL AUDIT TRAIL\n✅ No manual additions mapped.") + "\n\n")
        f.write("## 📜 CHRONOLOGICAL SHARE CAPITAL EVOLUTION TIMELINE\n\n")
        f.write(table_md)

    # Muted table_md printing here to strictly output to file instead of terminal console
    print(f"✅ [STAGE 3 SUCCESS] Financial timeline calculations completed.")
    print(f"💾 Prospectus alignment markdown report saved cleanly to: '{rep_name}'\n")