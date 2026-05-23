#!/usr/bin/env python3
"""
S45 Capital Markets Automation - Stage 1: Document Linker
=========================================================
Ingests unstructured markdown documents, extracts primary metadata fields via 
isolated LLM execution crews, and serializes an initial draft parent-child relationship tree.

Usage:
------
python stage1_linker.py ./sample1
"""

import os
import re
import sys
import logging
import hashlib
from typing import List, Optional, Dict, Literal
from pydantic import BaseModel, Field
from crewai import Agent, Task, Crew, Process, LLM
from dotenv import load_dotenv

load_dotenv(override=True)

LOG_FORMAT = "%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
logging.basicConfig(level=logging.INFO, format=LOG_FORMAT, handlers=[logging.StreamHandler(sys.stdout)])
logger = logging.getLogger("Stage1_Linker")

DEFAULT_MODEL = os.getenv("OPENROUTER_MODEL_NAME", "nvidia/nemotron-3-super-120b-a12b:free")
if not DEFAULT_MODEL.startswith("openrouter/"):
    DEFAULT_MODEL = f"openrouter/{DEFAULT_MODEL}"

# =====================================================================
# PYDANTIC EXTRACTION SCHEMAS
# =====================================================================

class ShareClassBreakdown(BaseModel):
    share_type: str
    number_of_shares: int
    face_value: float
    total_nominal_value: float


class RawEventExtraction(BaseModel):
    company_name: str
    document_name: str
    document_type: Literal["SH-7", "PAS-3", "PAS-5", "BOARD_RESOLUTION", "EGM_MINUTES", "NOTICE_OF_EGM", "MOA", "UNKNOWN"]
    meeting_date: Optional[str] = None
    resolution_block_capital: Optional[float] = None
    explanatory_block_capital: Optional[float] = None
    shares_breakdown: List[ShareClassBreakdown] = []
    citation_snippet: str


class TreeNode(BaseModel):
    doc_id: str
    document_name: str
    document_type: str
    authorized_capital: Optional[float] = None
    is_parent: bool = False


class EventCluster(BaseModel):
    date: str
    parent_node: Optional[TreeNode] = None
    children: List[TreeNode] = []

# =====================================================================
# CORE ENGINE EXTRACTION METHODS
# =====================================================================

class LinkerEngine:
    def __init__(self, docs_directory: str, model_name: str = DEFAULT_MODEL):
        self.docs_directory = docs_directory
        self.raw_extractions: Dict[str, RawEventExtraction] = {}
        self.detected_company_name: str = "Company"
        self.llm = LLM(model=model_name, temperature=0.0)

    def ingest_and_deduplicate(self) -> Dict[str, str]:
        unique_docs = {}
        seen_hashes = set()
        for root, _, files in os.walk(self.docs_directory):
            for file in files:
                if file.endswith(".md") and not file.startswith("tree-") and not file.startswith("DRHP_") and not file.startswith("verified_graph_"):
                    file_path = os.path.join(root, file)
                    try:
                        with open(file_path, "r", encoding="utf-8") as f:
                            content = f.read()
                        h = hashlib.sha256(content.encode("utf-8")).hexdigest()
                        if h not in seen_hashes:
                            seen_hashes.add(h)
                            unique_docs[file] = content
                    except Exception as err:
                        logger.error(f"Error reading {file}: {err}")
        return unique_docs

    def build_extraction_crew(self, doc_name: str, doc_content: str) -> Crew:
        analyst = Agent(
            role="Lead Corporate Compliance Auditor",
            goal="Examine unstructured corporate filings to index legal entity attributes with 100% precision.",
            backstory="Senior forensic accountant specialized in Indian MCA registrations, filings, and capital histories.",
            llm=self.llm
        )
        task = Task(
            description=(
                f"Analyze the markdown document: '{doc_name}'. Map context into the designated schema model.\n"
                f"Identify 'company_name', 'document_type' (SH-7, PAS-3, etc.), 'meeting_date' (DD/MM/YYYY), "
                f"and extract resolution/explanatory capitals with complete share breakdowns if available.\n\n"
                f"--- START DOCUMENT CONTENT ---\n{doc_content}\n--- END DOCUMENT CONTENT ---"
            ),
            expected_output="JSON validation object.",
            agent=analyst,
            output_json=RawEventExtraction
        )
        return Crew(agents=[analyst], tasks=[task], verbose=False)

    def process_all_documents(self):
        documents = self.ingest_and_deduplicate()
        for name, content in documents.items():
            logger.info(f"Agent executing metadata extraction on: '{name}'")
            try:
                crew = self.build_extraction_crew(name, content)
                result = crew.kickoff()
                if result and result.raw:
                    data = result.pydantic if hasattr(result, 'pydantic') and result.pydantic else RawEventExtraction.model_validate_json(result.raw)
                    self.raw_extractions[name] = data
                    if data.company_name and self.detected_company_name == "Company":
                        self.detected_company_name = re.sub(r'[\\/*?:"<>|]', "", data.company_name).strip().replace(" ", "_")
            except Exception as err:
                logger.error(f"Failed extraction on document {name}: {err}")

    def construct_relationship_tree(self) -> Dict[str, EventCluster]:
        clusters: Dict[str, EventCluster] = {}
        doc_counter = 1
        sorted_extractions = sorted(self.raw_extractions.values(), key=lambda x: 0 if x.document_type in ["SH-7", "PAS-3", "PAS-5"] else 1)
        
        for doc in sorted_extractions:
            date_match = re.search(r'\d{2}/\d{2}/\d{4}', (doc.meeting_date or "").replace("-", "/"))
            date_key = date_match.group(0) if date_match else "UNKNOWN_DATE"
            clusters.setdefault(date_key, EventCluster(date=date_key, children=[]))

            cap_val = doc.resolution_block_capital or doc.explanatory_block_capital
            node = TreeNode(
                doc_id=f"DOC-{doc_counter:03d}", document_name=doc.document_name,
                document_type=doc.document_type, authorized_capital=cap_val,
                is_parent=doc.document_type in ["SH-7", "PAS-3", "PAS-5"]
            )
            doc_counter += 1

            if node.is_parent and clusters[date_key].parent_node is None:
                clusters[date_key].parent_node = node
            else:
                clusters[date_key].children.append(node)
        return clusters

    def serialize_tree_to_markdown(self, clusters: Dict[str, EventCluster]) -> str:
        md = f"# 🌳 DOCUMENT HIERARCHY TREE: {self.detected_company_name.replace('_', ' ')}\n"
        md += "> **CRITICAL SYSTEM NOTE:** Do not delete or modify the `[ID: DOC-XXX]` markers. You can move child\n"
        md += "> attachment lines underneath different parent blocks to correct relationship paths manually.\n\n"
        for date, cluster in sorted(clusters.items()):
            md += f"- ## 📅 Corporate Event Date: {date}\n"
            if cluster.parent_node:
                p = cluster.parent_node
                cap_str = f" (Authorized Capital Ceiling: INR {p.authorized_capital:,.2f})" if p.authorized_capital else ""
                md += f"  - **[Parent Filling Form]** {p.document_name} [Type: {p.document_type}] [ID: {p.doc_id}]{cap_str}\n"
            else:
                md += "  - **[Parent Filling Form]** Missing / Orphan Attachment Root\n"
            for child in cluster.children:
                md += f"    - **[Child Attachment]** {child.document_name} [Type: {child.document_type}] [ID: {child.doc_id}]\n"
            md += "\n"
        return md


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("❌ Usage Error: Pass target unstructured file directory folder parameter.")
        sys.exit(1)

    input_dir = sys.argv[1]
    engine = LinkerEngine(docs_directory=input_dir)
    engine.process_all_documents()

    if not engine.raw_extractions:
        logger.error("No raw parameters harvested. Check target data directory content.")
        sys.exit(1)

    output_name = f"tree-{engine.detected_company_name}.md"
    backup_name = f".tree-{engine.detected_company_name}.md.bak"

    if os.path.exists(output_name):
        print(f"⚠️ Warning: Target reference file layout alignment map '{output_name}' already exists.")
        print(f"👉 Proceed directly to run the verification stage script: python stage2_validator.py {output_name}")
        sys.exit(0)

    clusters = engine.construct_relationship_tree()
    markdown_tree = engine.serialize_tree_to_markdown(clusters)

    with open(output_name, "w", encoding="utf-8") as f: f.write(markdown_tree)
    with open(backup_name, "w", encoding="utf-8") as f: f.write(markdown_tree)

    print(f"\n✅ [STAGE 1 COMPLETE] Document relationship structure compiled.")
    print(f"📝 Editable baseline map file saved to: '{output_name}'")
    print(f"🔒 Hidden backup asset file generated at: '{backup_name}'")
    print(f"\n👉 Next Steps: Review and manually correct relationships inside '{output_name}',")
    print(f"   then pass it to Stage 2: python stage2_validator.py {output_name}\n")