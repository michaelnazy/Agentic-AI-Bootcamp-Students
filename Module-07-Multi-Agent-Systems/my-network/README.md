# Job Application Desk (A2A Network)

## Architecture Diagram
```mermaid
graph TD
    lead[Lead Router] --> skills[Local: Skills]
    lead --> gaps[Local: Gaps]
    lead --> recruiter((Remote: Recruiter Desk))
    skills --> decision[Decision Logic]
    gaps --> decision
    recruiter --> decision