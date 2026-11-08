# Team Charter

**Purpose:** Define team roles, responsibilities, and decision authority.

**Date Established:** 2026-11-08  
**Next Review:** 2026-11-21 (Post-Demo)

---

## Executive Summary

**Team5 Objective:** Build a demo-ready AI-powered agent for ShiokMart's Q&A and returns workflow.

**Demo Date:** Saturday, November 21, 2026  
**Team Size:** 4 members (Product Owner, Tech Lead, Agent Developer, Data Engineer)  
**Key Constraint:** Single-operator demo (no authentication required)

---

## Team Roles

### Product Owner: [Name TBD]

**Mission:** Ensure the agent solves real customer problems and meets demo requirements.

**Core Responsibility:**
- Define and prioritize what the agent should do
- Verify agent responses match business requirements
- Own demo readiness and customer narrative
- Advocate for feature completeness vs. technical perfection

**Key Decisions:**
- Feature scope (what the agent can help with)
- Demo script and flow
- Trade-offs: complexity vs. demo time

**Authority:**
- ✅ Final decision on what features to include
- ✅ Approval for demo script and messaging
- ✅ Priority when conflicts arise
- ⬜ Escalates to Program Manager if blocked

**Deliverables:**
- Demo script (by Wed 19 Nov)
- Feature list and customer scenarios
- Acceptance criteria for each feature

**Communication:**
- Meets tech lead daily during crunch week
- Reviews architecture decisions for feasibility
- Validates data quality reports

---

### Tech Lead: [Name TBD]

**Mission:** Ensure architecture is sound, code is maintainable, and system performs.

**Core Responsibility:**
- Design system architecture (layers, APIs, data flows)
- Make technical decisions (frameworks, libraries, patterns)
- Set code quality standards (tests, linting, reviews)
- Unblock technical barriers
- Own deployment and infrastructure

**Key Decisions:**
- Architecture design (layers, components, interactions)
- Technology choices (LangGraph, Streamlit, MySQL, etc.)
- Testing strategy (unit, integration, E2E)
- Performance requirements (latency, throughput)

**Authority:**
- ✅ Final decision on technical approach
- ✅ Approval for major architectural changes
- ✅ Authority to require code reviews
- ⬜ Escalates to PO if feature is infeasible

**Deliverables:**
- Architecture documentation (DONE)
- Design decisions and rationale (DONE)
- Code quality standards (AGENTS.md — DONE)
- Test plan and results
- Performance validation

**Communication:**
- Owns ARCHITECTURE.md and DECISIONS.md
- Leads daily standups during integration week
- Reviews all PRs before merge
- Communicates blockers to PO immediately

---

### Agent Developer: [Name TBD]

**Mission:** Build the LangGraph workflow that powers the agent.

**Core Responsibility:**
- Implement agent logic (routing, grounding, guardrails)
- Prompt engineering and tuning
- Integration with business logic tools
- Agent testing (behavior, consistency, safety)
- Demo rehearsal and refinement

**Key Decisions:**
- Workflow design (how agent routes queries)
- Prompt strategies (system message, examples, formatting)
- Tool selection (which data sources to query)
- Safety guardrails (what agent can and cannot do)

**Authority:**
- ✅ Final decision on workflow logic
- ✅ Approval for prompt changes
- ✅ Authority to add guardrails
- ⬜ Escalates to Tech Lead for architecture issues
- ⬜ Escalates to PO for scope changes

**Deliverables:**
- Agent workflow (LangGraph implementation)
- Prompt templates and examples
- Tool integration code
- Agent behavior test cases
- Demo rehearsal results

**Communication:**
- Owns agent behavior and grounding
- Reviews data engineer's tool outputs
- Tests with PO on demo scenarios
- Documents known limitations and edge cases

---

### Data Engineer: [Name TBD]

**Mission:** Ensure data is clean, accessible, and well-documented.

**Core Responsibility:**
- Database schema design and optimization
- Data quality validation and audits
- Tool implementation (queries, transformations)
- Data pipeline and refresh strategy
- Demo data setup and verification

**Key Decisions:**
- Schema design (tables, indexes, relationships)
- Data cleansing strategy (handling bad data)
- Tool implementations (what queries return)
- Performance optimization (latency, throughput)

**Authority:**
- ✅ Final decision on data modeling
- ✅ Approval for schema changes
- ✅ Authority to flag data quality issues
- ⬜ Escalates to Tech Lead for performance issues
- ⬜ Escalates to PO for data scope

**Deliverables:**
- Database schema (DONE)
- Data quality reports (DONE)
- Tool implementations (queries)
- Data validation scripts
- Demo dataset and refresh instructions

**Communication:**
- Owns data quality reporting
- Reviews agent's tool usage patterns
- Communicates performance constraints
- Provides data for PO's demo scenarios

---

## Decision-Making Framework

### Decision Types & Authority

| Decision Type | Authority | Input | Timeline |
|---------------|-----------|-------|----------|
| **Feature Scope** | PO | Tech Lead, Agent Dev | Same day |
| **Architecture** | Tech Lead | PO, others | Same day |
| **Workflow Logic** | Agent Dev | Tech Lead, Data Eng | Same day |
| **Data Model** | Data Eng | Tech Lead, Agent Dev | Same day |
| **Priority Conflict** | Tech Lead | PO opinion weighted | Same day |
| **Design Conflict** | Tech Lead | All input sought | 1 day |
| **Major Pivot** | PO | Tech Lead feasibility check | 1 day |

### Escalation Path

```
Regular Decision (tech, data, workflow)
       ↓
Tech Lead makes call or seeks consensus
       ↓
If blocked: PO decides based on demo impact
```

### Approval Gates

**Before Integration Week (Week 2):**
- ✅ Architecture approved by Tech Lead
- ✅ Database schema approved by Tech Lead
- ✅ Demo script approved by PO

**Before Demo Day:**
- ✅ All tests passing (Tech Lead)
- ✅ Agent behavior validated (PO)
- ✅ Data quality confirmed (Data Eng)
- ✅ Demo rehearsal successful (All)

---

## Communication Protocols

### Daily Standups (During Crunch Week)
**When:** 9:00 AM daily, Mon-Sat (Nov 8-20)  
**Duration:** 15 minutes  
**Attendees:** All 4 team members  
**Format:**
1. What's done since yesterday?
2. What's blocked?
3. What's priority today?
4. Any risks or concerns?

**Owner:** Tech Lead facilitates

---

### Weekly Planning (Every Friday)
**When:** 4:00 PM Fridays  
**Duration:** 30 minutes  
**Attendees:** Tech Lead, PO (others optional)  
**Topics:**
- Week recap (what went well, what didn't)
- Next week priorities
- Risk/blocker review
- Demo readiness check

---

### Decision Meetings (As Needed)
**When:** Scheduled within 4 hours if needed  
**Duration:** 30 minutes max  
**Attendees:** Decision maker + relevant stakeholders  
**Format:** Issue → Options → Recommendation → Decision → Action

---

### Code Review Process
**Owner:** Tech Lead + Agent Dev reviews  
**Standard:** All PRs require 2 approvals  
**Checklist:**
- [ ] Code follows AGENTS.md standards
- [ ] Tests included and passing
- [ ] Documentation updated
- [ ] No security issues (secrets, SQL injection, etc.)
- [ ] Imports follow shiokmart.* convention

**Timeline:** 4-hour turnaround during crunch week

---

## Responsibilities by Phase

### Week 1 (Nov 1-7): Foundation ✅
| Role | Deliverable | Status |
|------|------------|--------|
| Tech Lead | Architecture design | ✅ Done |
| Data Eng | Database schema & audit | ✅ Done |
| Agent Dev | Workflow design sketch | ✅ Done |
| PO | Feature list & narrative | ✅ Done |

### Week 2 (Nov 8-14): Integration & Testing 🟡
| Role | Deliverable | Status |
|------|------------|--------|
| Tech Lead | MySQL integration | 🟡 In progress |
| Data Eng | Tool implementations | 🟡 In progress |
| Agent Dev | Workflow implementation | 🟡 In progress |
| PO | Demo script draft | ⬜ Pending |

### Week 3 (Nov 15-20): Demo Prep 🟡
| Role | Deliverable | Status |
|------|------------|--------|
| Tech Lead | Performance optimization | ⬜ Pending |
| Data Eng | Final data validation | ⬜ Pending |
| Agent Dev | Behavior refinement | 🟡 In progress |
| PO | Demo rehearsal & feedback | ⬜ Pending |

### Demo Day (Sat 21 Nov) 🎯
| Role | Responsibility | Status |
|------|----------------|--------|
| Tech Lead | Technical support (backup) | ⬜ Ready |
| Data Eng | Database monitoring | ⬜ Ready |
| Agent Dev | Demo execution (primary) | ⬜ Ready |
| PO | Customer narrative & Q&A | ⬜ Ready |

---

## Conflict Resolution

### Technical vs. Scope Conflict
**Scenario:** "Agent feature X is too hard to build by demo day"

**Resolution Process:**
1. Agent Dev reports to Tech Lead with options
2. Tech Lead evaluates: Is it really infeasible?
3. If yes → Tech Lead negotiates with PO
4. PO decides: Simplify feature, defer it, or find workaround
5. Team implements decision

---

### Priority Conflicts
**Scenario:** "Should we optimize data latency or add more guardrails?"

**Resolution Process:**
1. Tech Lead frames options with trade-offs
2. PO decides based on demo impact
3. Team executes decision

---

### Resource/Time Conflicts
**Scenario:** "We're behind schedule, can we cut corners?"

**Resolution Process:**
1. Tech Lead identifies risks of cutting corners
2. Team brainstorms alternatives (work longer, parallel work, etc.)
3. PO makes final call on risk tolerance
4. Decision documented in DECISIONS.md

---

## Definition of Done

### For a Feature
- [ ] Code written and tested
- [ ] Imports follow shiokmart.* convention
- [ ] Tests (unit + integration) passing
- [ ] Documentation updated (docstrings, ARCHITECTURE, etc.)
- [ ] Code reviewed and approved
- [ ] Verified in demo scenario with PO

### For a Data Component
- [ ] Schema designed and approved
- [ ] Data loaded and validated
- [ ] Tools implement queries correctly
- [ ] Performance meets requirements
- [ ] Quality report completed

### For the Demo
- [ ] Script finalized and rehearsed
- [ ] All tech components working
- [ ] Data fresh and verified
- [ ] Contingency plan documented
- [ ] All team members briefed

---

## Knowledge & Backup

### Documentation Owners
| Document | Owner | Backup |
|----------|-------|--------|
| ARCHITECTURE.md | Tech Lead | Agent Dev |
| DECISIONS.md | Tech Lead | All |
| Data quality reports | Data Eng | Agent Dev |
| Demo script | PO | Tech Lead |
| AGENTS.md | Tech Lead | PO |

### If Someone Is Out
- **PO unavailable:** Tech Lead makes feature decisions
- **Tech Lead unavailable:** Agent Dev owns architecture approvals (escalate major issues)
- **Agent Dev unavailable:** Tech Lead owns workflow decisions
- **Data Eng unavailable:** Tech Lead owns data decisions

---

## Success Criteria

**By Demo Day (Sat 21 Nov):**
- ✅ Agent responds to Q&A queries with grounded data
- ✅ Agent handles returns/refunds correctly
- ✅ All demo scenarios work without errors
- ✅ Judges impressed by data quality & documentation
- ✅ Smooth demo execution (no technical hiccups)

**Post-Demo:**
- Team reflects on what went well/poorly
- Update DECISIONS.md with lessons learned
- Document follow-up work (ADR-007, etc.)

---

**Version:** 0.1  
**Last Updated:** 2026-11-08  
**Next Review:** 2026-11-21  
**Owner:** Tech Lead  
**Related Docs:** [AGENTS.md](../../AGENTS.md), [TIMELINE.md](./TIMELINE.md), [RISK_LOG.md](./RISK_LOG.md)
