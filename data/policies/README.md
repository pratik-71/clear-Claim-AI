# Policy & Hospital Bill Samples (`data/policies/`)

Place real or sample insurance policy rulebooks and hospital bills (`.pdf`) in this folder for **Phase 6** ETL ingestion.

## Recommended Samples
- **Medicare / Commercial Policy PDFs:** Multi-page rulebooks with CPT fee schedules, prior-authorization tables, and exclusion sections.
- **Sample Hospital Bills:** Outpatient, imaging (MRI/CT), and emergency room bills with CPT codes and line-item charges.

## Usage
Run `backend/app/services/etl/docling_parser.py` to convert PDFs in this directory into table-safe Markdown/JSON for chunking and embedding in Phase 7.
