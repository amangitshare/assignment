#!/usr/bin/env python3
"""
Stage 2: Graph Validator & Discrepancy Shield
=============================================
Ingests human-reviewed markdown relationship maps, compiles a semantic audit log 
of changes made by the user against the hidden backup, and dumps a frozen 
data artifact exchange JSON file using your corporate agent engine extraction context.

Usage:
------
python stage2_validator.py <path_to_tree_markdown_file> <path_to_raw_filings_folder>
"""

import os
import re
import sys
import json
import logging
# Importing precisely from your capital_agent.py context
from capital_agent import CorporateEvolutionEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("Stage2_Validator")

class TreeAuditor:
    @staticmethod
    def parse_markdown_to_dict(md_content: str) -> dict:
        """Extracts parent-child cluster groupings keyed by corporate event date anchors."""
        mappings = {}
        current_date = "UNKNOWN_DATE"
        for line in md_content.splitlines():
            if "📅 Corporate Event Date:" in line:
                match = re.search(r'📅 Corporate Event Date:\s*([^\s]+)', line)
                if match: 
                    current_date = match.group(1).strip()
            doc_match = re.search(r'\[ID:\s*(DOC-\d+)\]', line)
            if doc_match:
                mappings.setdefault(current_date, []).append(doc_match.group(1))
        return mappings

    def diff_trees(self, orig_md: str, mod_md: str) -> str:
        """Generates a human-readable audit verification diff trace string."""
        orig = self.parse_markdown_to_dict(orig_md)
        mod = self.parse_markdown_to_dict(mod_md)
        report = "### 🔍 HUMAN REVIEW REVISION LOG & STRUCTURAL AUDIT TRAIL\n"
        all_dates = set(orig.keys()).union(set(mod.keys()))
        changed = False
        
        for date in all_dates:
            added = set(mod.get(date, [])) - set(orig.get(date, []))
            removed = set(orig.get(date, [])) - set(mod.get(date, []))
            if added or removed:
                changed = True
                report += f"- **Date Cluster {date}:**\n"
                for idx in added: 
                    report += f"  - ➕ Linked: Document ID {idx} was shifted into this cluster group.\n"
                for idx in removed: 
                    report += f"  - ➖ Unlinked: Document ID {idx} was shifted out of this cluster group.\n"
        if not changed: 
            report += "✅ No manual structure modifications or custom overrides detected.\n"
        return report

if __name__ == "__main__":
    if len(sys.argv) < 3 or not sys.argv[1].endswith(".md"):
        print("❌ Usage Error: Provide both the specific markdown tree path AND the raw filings folder path.")
        print("👉 Format: python stage2_validator.py <tree_file.md> <raw_filings_folder>")
        sys.exit(1)

    tree_path = sys.argv[1]
    input_folder = sys.argv[2]
    
    # Isolate company name token from the markdown file name base string
    company_token = os.path.basename(tree_path).replace("tree-", "").replace(".md", "")
    
    # Locate the companion backup tracking log file in the same directory as the target tree markdown
    tree_dir = os.path.dirname(tree_path) if os.path.dirname(tree_path) else "."
    bak_path = os.path.join(tree_dir, f".tree-{company_token}.md.bak")
    output_json = os.path.join(tree_dir, f"verified_graph_{company_token}.json")

    if not os.path.exists(tree_path):
        print(f"❌ Error: Target layout map file does not exist at: {tree_path}")
        sys.exit(1)
    if not os.path.exists(bak_path):
        print(f"❌ Error: Tracking reference baseline layout map backup file missing at: {bak_path}")
        sys.exit(1)
    if not os.path.isdir(input_folder):
        print(f"❌ Error: Provided folder path parameter does not exist: {input_folder}")
        sys.exit(1)

    with open(bak_path, "r", encoding="utf-8") as f: 
        orig_tree = f.read()
    with open(tree_path, "r", encoding="utf-8") as f: 
        mod_tree = f.read()

    auditor = TreeAuditor()
    user_mappings = auditor.parse_markdown_to_dict(mod_tree)

    if not user_mappings or all(len(v) == 0 for v in user_mappings.values()):
        print("❌ Formatting Error: Failed to extract structural [ID: DOC-XXX] records from markdown.")
        print("👉 Please review the structure formatting of your edited tree mapping file and run again.")
        sys.exit(1)

    diff_report = auditor.diff_trees(orig_tree, mod_tree)
    print("\n" + diff_report)

    # Run the underlying agent engine extraction over the specified raw documents folder path
    logger.info(f"Initializing parsing extraction engine over location: '{input_folder}'")
    engine = CorporateEvolutionEngine(docs_directory=input_folder)
    engine.run_batch_extraction()

    # FIXED: Check if list or dict, and process safely to resolve the AttributeError
    serialized_extractions = {}
    
    if isinstance(engine.raw_extractions, list):
        # Loop through the list elements directly and index using internal attributes
        for data_model in engine.raw_extractions:
            # Check for a 'document_name' or 'file_name' field to serve as our index key
            filename = getattr(data_model, 'document_name', None) or getattr(data_model, 'file_name', 'UNKNOWN_FILE')
            
            # If the model itself is a Pydantic object, serialize via model_dump(), otherwise use dict coercion
            if hasattr(data_model, 'model_dump'):
                serialized_extractions[filename] = data_model.model_dump()
            elif hasattr(data_model, 'dict'):
                serialized_extractions[filename] = data_model.dict()
            else:
                serialized_extractions[filename] = dict(data_model)
    else:
        # Fallback handling just in case it resolves as a dictionary layout structure
        for filename, data_model in engine.raw_extractions.items():
            if hasattr(data_model, 'model_dump'):
                serialized_extractions[filename] = data_model.model_dump()
            else:
                serialized_extractions[filename] = data_model

    payload = {
        "company_name": company_token,
        "user_mappings": user_mappings,
        "raw_extractions": serialized_extractions,
        "diff_report": diff_report
    }

    with open(output_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"📊 [STAGE 2 SUCCESS] Verified relationship layout snapshot saved safely.")
    print(f"💾 Frozen graph configuration written to: '{output_json}'")
    print(f"👉 Proceed to execute the compliance pipeline: python stage3_processor.py {output_json}\n")