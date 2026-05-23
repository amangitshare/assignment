import os
import re
import json
import hashlib
from typing import List, Optional, Dict, Literal
from pydantic import BaseModel, Field
from crewai import Agent, Task, Crew, Process, LLM
from dotenv import load_dotenv

# Use override=True to ensure .env variables take precedence over system environment variables
load_dotenv(override=True)

# =====================================================================
# 1. PYDANTIC SCHEMAS FOR STRUCTURED OUTPUTS & VERIFICATION
# To run the script using your virtual environment, use the following command in your terminal:

#    1 .\venv\Scripts\python.exe capital_agent.py
# =====================================================================

class ShareClassBreakdown(BaseModel):
    share_type: str = Field(description="Type of shares, e.g., Equity Shares or Preference Shares")
    number_of_shares: int = Field(description="Absolute count of shares as an integer")
    face_value: float = Field(description="Nominal/Face value per share in INR")
    total_nominal_value: float = Field(description="Total value (shares * face_value) in INR")

class RawEventExtraction(BaseModel):
    company_name: str = Field(description="Full legal name of the company as stated in the document")
    document_name: str = Field(description="Name of the file being processed")
    document_type: Literal["SH-7", "PAS-3", "BOARD_RESOLUTION", "EGM_MINUTES", "NOTICE_OF_EGM", "MOA", "UNKNOWN"]
    meeting_date: Optional[str] = Field(None, description="The date of the meeting/resolution in DD/MM/YYYY format")
    
    # Internal text zones captured to screen for internal contradictions
    resolution_block_capital: Optional[float] = Field(None, description="The target capital stated inside the primary legal resolution/form field block")
    explanatory_block_capital: Optional[float] = Field(None, description="The target capital stated inside the background context or explanatory statements")
    
    shares_breakdown: List[ShareClassBreakdown] = Field(default=[], description="Detailed split of shares extracted from this specific document")
    citation_snippet: str = Field(description="Exact snippet of text from the file confirming these numbers")

class FinalTimelineRow(BaseModel):
    date_of_change: str = Field(description="DD/MM/YYYY date of the event")
    meeting_type: str = Field(description="AGM / EGM or Allotment Snapshot")
    particulars: str = Field(description="Contextual description of the change transaction")
    from_capital: str = Field(description="Pre-event capital state or FLAGGED_UNKNOWN")
    to_capital: str = Field(description="Post-event capital state or FLAGGED_UNKNOWN")
    row_status: Literal["RECONCILED", "FLAGGED_DISCREPANCY", "TIMELINE_GAP"]
    integrity_notes: str = Field(description="Highly specific warnings detailing any math, internal, or multi-file mismatches found")
    lineage: str = Field(description="List of files cross-examined to build this row")


# =====================================================================
# 2. THE CHRONOLOGICAL GRAPH & ENGINEERING PIPELINE CLASS
# =====================================================================

class CorporateEvolutionEngine:
    def __init__(self, docs_directory: str):
        self.docs_directory = docs_directory
        self.raw_extractions: List[RawEventExtraction] = []
        self.detected_company_name: Optional[str] = None
        
        # Core OpenRouter/LLM Setup - Using environment variables for flexibility
        model_name = os.getenv("OPENROUTER_MODEL_NAME", "nvidia/nemotron-3-super-120b-a12b:free")
        if not model_name.startswith("openrouter/"):
            model_name = f"openrouter/{model_name}"
            
        print(f"🤖 Initializing LLM with model: {model_name}")
        self.llm = LLM(
            model=model_name,
            temperature=0.0,
        )

    def load_and_deduplicate_md_files(self) -> Dict[str, str]:
        """Reads clean markdown documents, scanning recursively, and blocks processing duplicates by checking hashes."""
        unique_documents = {}
        seen_hashes = set()

        if not os.path.exists(self.docs_directory):
            raise FileNotFoundError(f"Directory path '{self.docs_directory}' does not exist.")

        # Traverse directories and subdirectories recursively using os.walk
        for root, _, files in os.walk(self.docs_directory):
            for filename in files:
                if filename.endswith(".md"):
                    file_path = os.path.join(root, filename)
                    try:
                        with open(file_path, "r", encoding="utf-8") as f:
                            content = f.read()
                        
                        # Compute content signature hash
                        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
                        if content_hash not in seen_hashes:
                            seen_hashes.add(content_hash)
                            unique_documents[filename] = content
                    except Exception as e:
                        print(f"⚠️ Failed to read file {file_path}: {e}")
                        
        return unique_documents

    def load_md_files(self) -> Dict[str, str]:
        """Reads all markdown documents from the directory recursively without deduplication."""
        documents = {}

        if not os.path.exists(self.docs_directory):
            raise FileNotFoundError(f"Directory path '{self.docs_directory}' does not exist.")

        for root, _, files in os.walk(self.docs_directory):
            for filename in files:
                if filename.endswith(".md"):
                    file_path = os.path.join(root, filename)
                    try:
                        with open(file_path, "r", encoding="utf-8") as f:
                            documents[filename] = f.read()
                    except Exception as e:
                        print(f"⚠️ Failed to read file {file_path}: {e}")
                        
        return documents

    def build_extraction_crew(self, doc_name: str, doc_content: str) -> Crew:
        """Assembles isolated CrewAI architecture to extract metadata out of one document."""
        
        extractor_agent = Agent(
            role="Corporate Compliance Compliance Analyst",
            goal="Read corporate markdown filings and isolate structural share records and company identification with absolute precision.",
            backstory="You are a meticulous compliance auditor specialized in Indian MCA filings (SH-7, PAS-3) and corporate resolutions.",
            verbose=False,
            allow_delegation=False,
            llm=self.llm
        )

        extraction_task = Task(
            description=(
                f"Analyze the markdown document text provided below from the file '{doc_name}'.\n"
                f"Extract data matching the schema framework.\n\n"
                f"CRITICAL ASSIGNMENT INSTRUCTIONS:\n"
                f"0. Identify the full legal 'company_name' of the entity this document pertains to.\n"
                f"1. Isolate the 'meeting_date' if mentioned in headers or transaction tables.\n"
                f"2. Look for target authorized capitals in two distinct fields: the formal clause/form input area (resolution_block_capital) "
                f"and the surrounding explanatory narrative/background statements (explanatory_block_capital).\n"
                f"3. Break down the shares array tracking count, face value, and nominal totals.\n"
                f"4. Provide the exact string segment from the text as a citation tracker.\n\n"
                f"--- START DOCUMENT CONTENT ---\n{doc_content}\n--- END DOCUMENT CONTENT ---"
            ),
            expected_output="A perfectly filled structured JSON object mapping the document's internal capital parameters.",
            agent=extractor_agent,
            output_json=RawEventExtraction
        )

        return Crew(agents=[extractor_agent], tasks=[extraction_task], process=Process.sequential, verbose=False)

    def run_batch_extraction(self):
        """Iterates through markdown batch and harvests facts."""
        documents = self.load_md_files()
        print(f"🚀 Loaded {len(documents)} markdown filings for execution processing...")
        
        for name, text in documents.items():
            print(f"📁 Analyzing data parameters inside: {name}")
            try:
                crew = self.build_extraction_crew(name, text)
                raw_result = crew.kickoff()
                
                if not raw_result or not raw_result.raw:
                    print(f"⚠️ Empty response received for document {name}")
                    continue

                # Human readable formatting for the raw output - Always print for visibility
                print(f"📄 Raw LLM Output for {name}:")
                try:
                    # Attempt to pretty-print as JSON if possible
                    parsed_json = json.loads(raw_result.raw)
                    print(json.dumps(parsed_json, indent=4))
                except:
                    # Fallback to plain text print
                    print(raw_result.raw)
                print("-" * 30)

                # Extract structured output from CrewAI response
                try:
                    # CrewAI with output_json puts the validated object in .pydantic if successful
                    if hasattr(raw_result, 'pydantic') and raw_result.pydantic:
                        extracted_data = raw_result.pydantic
                    else:
                        extracted_data = RawEventExtraction.model_validate_json(raw_result.raw)
                    
                    self.raw_extractions.append(extracted_data)
                    
                    # Store the company name from the first valid extraction if not already set
                    if not self.detected_company_name and extracted_data.company_name:
                        self.detected_company_name = extracted_data.company_name
                except Exception as e:
                    print(f"⚠️ Failed to map Pydantic validation structure on document {name}: {e}")
                    
            except Exception as e:
                print(f"❌ Critical error during extraction for document {name}: {e}")

    def synthesize_evolution_timeline(self) -> List[FinalTimelineRow]:
        """Executes the multi-tiered defensive validation logic across grouped event bundles."""
        final_rows = []
        
        # 1. Construct Parent-Child Event Clusters mapped by Meeting Date Anchor
        event_bundles: Dict[str, List[RawEventExtraction]] = {}
        for extract in self.raw_extractions:
            if extract.meeting_date:
                # Standardize key tracking format
                date_key = extract.meeting_date.strip()
                event_bundles.setdefault(date_key, []).append(extract)
            else:
                # If an standalone file doesn't declare a date, tag it to allow verification review
                event_bundles.setdefault("UNKNOWN_DATE", []).append(extract)

        # Sort the timeline chronological order using date parsing keys
        sorted_dates = sorted(
            [d for d in event_bundles.keys() if d != "UNKNOWN_DATE"],
            key=lambda x: [int(i) for i in re.split(r'[-/]', x)[::-1]]
        )

        # 2. Process Event Clusters and apply Defensive Code Guardrails
        for date_str in sorted_dates:
            bundle = event_bundles[date_str]
            
            # Determine if this milestone represents an Alteration change event or an Allotment verification row
            is_alteration = any(d.document_type in ["SH-7", "EGM_MINUTES", "BOARD_RESOLUTION"] for d in bundle)
            is_allotment = any(d.document_type == "PAS-3" for d in bundle)
            
            linked_files = ", ".join([d.document_name for d in bundle])
            meeting_type = "EGM" if any(d.document_type == "EGM_MINUTES" for d in bundle) else "Board Meeting"
            if is_allotment and not is_alteration:
                meeting_type = "Allotment Snapshot"

            # Dynamic initialization vectors for checking discrepancies
            discrepancy_logs = []
            row_status = "RECONCILED"
            
            detected_to_cap = None
            detected_from_cap = None

            # Track global state across the bundle to flag internal anomalies
            for doc in bundle:
                # Tier 3A: Intra-Document Validation (Self-Contradiction Check)
                if doc.resolution_block_capital and doc.explanatory_block_capital:
                    if doc.resolution_block_capital != doc.explanatory_block_capital:
                        row_status = "FLAGGED_DISCREPANCY"
                        discrepancy_logs.append(
                            f"Intra-Doc Mismatch in '{doc.document_name}': Resolution block states ₹{doc.resolution_block_capital:,.2f} "
                            f"but Explanatory narrative says ₹{doc.explanatory_block_capital:,.2f}."
                        )

                # Tier 3B: Deterministic Mathematical Verification (The Code Firewall)
                for share_split in doc.shares_breakdown:
                    calculated_nominal = share_split.number_of_shares * share_split.face_value
                    if abs(calculated_nominal - share_split.total_nominal_value) > 0.01:
                        row_status = "FLAGGED_DISCREPANCY"
                        discrepancy_logs.append(
                            f"Math Corruption in '{doc.document_name}': {share_split.number_of_shares:,} shares * "
                            f"₹{share_split.face_value} does not match declared total nominal value of ₹{share_split.total_nominal_value:,.2f}."
                        )

                # Capture working totals for cross-file alignment tests
                if doc.document_type == "SH-7":
                    # For SH-7 parent forms, pull explicitly from the formal fields
                    detected_to_cap = doc.resolution_block_capital
                elif doc.document_type in ["EGM_MINUTES", "BOARD_RESOLUTION", "MOA"] and not detected_to_cap:
                    # Fallback capture from attachments if parent SH-7 fields are empty
                    detected_to_cap = doc.resolution_block_capital or doc.explanatory_block_capital

            # Tier 3C: Inter-Document Cross-Reconciliation (Bundle Mismatch Check)
            unique_caps_found = set()
            for doc in bundle:
                if doc.resolution_block_capital: unique_caps_found.add(doc.resolution_block_capital)
                if doc.explanatory_block_capital: unique_caps_found.add(doc.explanatory_block_capital)
            
            if len(unique_caps_found) > 1:
                row_status = "FLAGGED_DISCREPANCY"
                discrepancy_logs.append(
                    f"Inter-Doc Mismatch: Contradicting tracking parameters found across linked files. "
                    f"Distinct figures captured: {[f'{v:,.2f}' for v in unique_caps_found]}"
                )

            # Finalize fields based on validation outcome
            if row_status == "FLAGGED_DISCREPANCY":
                to_capital_str = "FLAGGED_UNKNOWN"
                notes = "; ".join(discrepancy_logs)
            else:
                to_capital_str = f"₹ {detected_to_cap:,.2f}" if detected_to_cap else "Unchanged"
                notes = "All linked deployment documents reconciled successfully with 100% precision."

            # Construct the timeline model tracking row
            new_row = FinalTimelineRow(
                date_of_change=date_str,
                meeting_type=meeting_type,
                particulars="Increase in Authorised Share Capital" if is_alteration else "Return of Share Allotment Guardrail Check",
                from_capital="Calculated dynamically via sequencing loop",
                to_capital=to_capital_str,
                row_status=row_status,
                integrity_notes=notes,
                lineage=linked_files
            )
            final_rows.append(new_row)

        # 3. Step 8: Macro-Timeline Chain Continuity Sequencing Loop
        # Resolve running historic states back-to-front
        for idx in range(len(final_rows)):
            if idx == 0:
                final_rows[idx].from_capital = "Initial Capital Setup"
            else:
                prev_to = final_rows[idx - 1].to_capital
                if prev_to == "FLAGGED_UNKNOWN":
                    final_rows[idx].from_capital = "FLAGGED_UNKNOWN_SEQUENCE_BREAK"
                    if final_rows[idx].row_status == "RECONCILED":
                        final_rows[idx].row_status = "TIMELINE_GAP"
                        final_rows[idx].integrity_notes = "Timeline link gap: Previous chronological transaction broke data chain lineage."
                else:
                    final_rows[idx].from_capital = prev_to

        return final_rows


# =====================================================================
# 3. RUNNER & RENDER CONTAINER SETUP
# =====================================================================

if __name__ == "__main__":
    # Point directly to the folder target directory "input-data" as requested
    TARGET_DIR = "./sample1"
    
    if not os.path.exists(TARGET_DIR):
        print(f"Creating '{TARGET_DIR}' folder directory. Please place your .md source documents inside it and rerun script.")
        os.makedirs(TARGET_DIR)
        exit(0)

    # Initialize agent framework engine
    engine = CorporateEvolutionEngine(docs_directory=TARGET_DIR)
    
    # Harvest data parameters
    engine.run_batch_extraction()
    
    # Synthesize timeline accounting for vulnerabilities
    compiled_timeline = engine.synthesize_evolution_timeline()

    # Render clean scannable Markdown output results table
    print("\n" + "="*50)
    print("📈 FINAL COMPLIANCE AUTHORISED CAPITAL RECONCILIATION TABLE")
    print("="*50 + "\n")
    
    markdown_table = (
        "| Date of Change | Meeting Type | Transaction Description | From Capital State | To Capital State | Row Status | Data Integrity Warning & Discrepancy Logs | Source Data Lineage |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |\n"
    )
    
    for row in compiled_timeline:
        markdown_table += (
            f"| {row.date_of_change} | {row.meeting_type} | {row.particulars} | {row.from_capital} | "
            f"**{row.to_capital}** | `{row.row_status}` | {row.integrity_notes} | *{row.lineage}* |\n"
        )
        
    print(markdown_table)
    
    # Save results to a file named <company-name>.md
    company_filename = engine.detected_company_name if engine.detected_company_name else "Reconciliation_Report"
    # Sanitize filename (remove characters that might be invalid in file names)
    company_filename = re.sub(r'[\\/*?:"<>|]', "", company_filename).strip().replace(" ", "_")
    output_file = f"{company_filename}.md"
    
    print(f"💾 Saving final results to: {output_file}")
    with open(output_file, "w", encoding="utf-8") as f:
        f.write("# 📈 FINAL COMPLIANCE AUTHORISED CAPITAL RECONCILIATION TABLE\n\n")
        f.write(markdown_table)
