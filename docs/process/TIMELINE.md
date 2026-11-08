# Project Timeline

**Project:** ShiokMart AI Agent Demo  
**Team:** Team5 (PO, Tech Lead, Agent Developer, Data Engineer)  
**Demo Date:** Saturday, November 21, 2026  
**Prep Duration:** 3 weeks (Nov 1 - Nov 20)

---

## Executive Summary

| Week | Phase | Focus | Status | Success Criteria |
|------|-------|-------|--------|------------------|
| **W1** | Foundation | Architecture & setup | ✅ Complete | Docs, schema, repo ready |
| **W2** | Integration | Code & testing | 🟡 Active | MySQL + agent working |
| **W3** | Polish | Demo prep | ⬜ Pending | Rehearsal successful |
| **Sat** | **DEMO DAY** | **Live presentation** | ⬜ TBD | Flawless execution |

---

## Week 1: Foundation (Nov 1-7) ✅ COMPLETE

**Goal:** Design system, plan work, establish standards.

### Monday, Nov 1
- ✅ **Repository Setup**
  - Initialize git repo with clean history
  - Create branch structure
  - Add .gitignore and initial files

### Tuesday, Nov 2 - Wednesday, Nov 3
- ✅ **Architecture Design**
  - Define 5-layer architecture
  - Sketch LangGraph workflow
  - Document data flows
  - Deliverable: `docs/architecture/ARCHITECTURE.md`

### Thursday, Nov 4
- ✅ **Database Design**
  - Design MySQL schema (orders, labels, refunds)
  - Run data audit on sample data
  - Identify data quality issues
  - Deliverable: `docs/data/er_diagram.md`, `data_quality_report.md`

### Friday, Nov 5
- ✅ **Project Refactor**
  - Reorganize code into `shiokmart/` package
  - Update imports and tests
  - Create AGENTS.md (team standards)
  - Deliverable: Refactor commit, AGENTS.md

### Saturday-Sunday, Nov 6-7
- ✅ **Documentation**
  - Complete ARCHITECTURE.md
  - Complete DECISIONS.md (6 ADRs)
  - Create project documentation index
  - Deliverable: Complete docs suite

**Week 1 Outcomes:**
- ✅ Architecture documented and approved
- ✅ Database schema finalized
- ✅ Repository structure established
- ✅ Team standards defined
- ✅ Data quality issues identified

---

## Week 2: Integration & Testing (Nov 8-14) 🟡 IN PROGRESS

**Goal:** Build and integrate all components. Verify functionality.

### Monday, Nov 8 (Today) 🟡
- ✅ **Docs Reorganization**
  - Organize `/docs` into 5 subdirectories (architecture/, data/, decisions/, process/, monitoring/)
  - Create INDEX.md (master table of contents)
  - Deliverable: Professional docs structure

- 🟡 **Missing Docs** (In Progress)
  - Create SETUP.md (developer environment) ✅
  - Create TEAM_CHARTER.md (roles & responsibilities) ✅
  - Create RISK_LOG.md (risk register) ✅
  - Create TIMELINE.md (this document) ✅

### Tuesday, Nov 9
- 🟡 **Agent Developer: Workflow Implementation**
  - Implement LangGraph workflow (routing logic)
  - Integrate guardrails (input/output validation)
  - Implement basic prompts
  - Target: Basic workflow functional

- 🟡 **Data Engineer: Tool Implementations**
  - Implement tools (order_status, return_reason, etc.)
  - Connect to MySQL
  - Validate query outputs
  - Target: All tools returning correct data

- 🟡 **Tech Lead: Integration & Testing**
  - Set up CI/CD pipeline (GitHub Actions)
  - Create integration test suite
  - Target: Tests runnable on CI

### Wednesday, Nov 10
- 🟡 **Product Owner: Demo Script Draft**
  - Write demo script (5-10 scenarios)
  - Define customer narrative
  - Get team feedback
  - Target: Script approved by Tech Lead

- 🟡 **Agent Dev: Prompt Tuning**
  - Refine system prompt
  - Test grounding (responses use tool data)
  - Add fallback messages
  - Target: Agent passes grounding tests

### Thursday, Nov 11
- 🟡 **End-to-End Testing**
  - Run full workflow from UI → Agent → DB → Response
  - Test error handling (bad queries, missing data, etc.)
  - Document issues
  - Target: Core scenarios working

- 🟡 **Performance Baseline**
  - Measure latency for typical queries
  - Identify slow queries
  - Plan optimizations
  - Target: Establish p50, p95 latency

### Friday, Nov 12
- ⬜ **Weekly Standup & Planning**
  - Review Week 2 progress
  - Identify blockers
  - Plan Week 3 priorities
  - Adjust timeline if needed

- ⬜ **Demo Scenario Validation**
  - Test demo script scenarios on actual system
  - Fix broken scenarios
  - Record what works/doesn't
  - Target: ≥80% of scenarios work

### Saturday-Sunday, Nov 13-14
- ⬜ **Catch-Up & Polish**
  - Fix failing tests
  - Optimize slow queries
  - Refine agent behavior
  - Target: All critical issues resolved

**Week 2 Success Criteria:**
- ✅ All components (agent, tools, guardrails) implemented
- ✅ MySQL integration working
- ✅ Demo script scenarios >80% successful
- ✅ All tests passing (unit + integration)
- ✅ Performance meets requirements

**Week 2 Risks to Monitor:**
- API cost overrun → Check spend_log.md weekly
- Agent hallucination → Run grounding tests daily
- Database issues → Monitor connection health
- Demo script viability → Test scenarios continuously

---

## Week 3: Demo Prep & Polish (Nov 15-20) ⬜ PENDING

**Goal:** Finalize demo, rehearse thoroughly, prepare for live presentation.

### Monday, Nov 15
- ⬜ **Performance Optimization**
  - Analyze query latency (slow component?)
  - Cache frequently-asked questions
  - Optimize prompts (reduce tokens)
  - Target: p95 latency < 5 sec

- ⬜ **Demo Script Refinement**
  - Lock down final script (3-5 scenarios)
  - Time each scenario (total < 10 min)
  - Prepare Q&A responses
  - Target: Demo polish complete

### Tuesday-Wednesday, Nov 16-17
- ⬜ **Comprehensive Testing**
  - Run full test suite (unit + integration + E2E)
  - Test error handling (edge cases)
  - Validate guardrails (malicious input)
  - Target: 100% test pass rate

- ⬜ **Behavior Refinement**
  - Adjust agent responses (tone, clarity, length)
  - Add humor/personality if appropriate
  - Test with sample customer scenarios
  - Target: Agent responses polished

### Thursday, Nov 18
- ⬜ **Data Validation**
  - Verify demo dataset (fresh, correct)
  - Validate data quality
  - Prepare backup queries (if main ones fail)
  - Target: Data ready to go

- ⬜ **Documentation Finalization**
  - Update TIMELINE.md with actual progress
  - Ensure all links work
  - Create demo troubleshooting guide
  - Target: Docs complete & accurate

### Friday, Nov 19 (DRESS REHEARSAL)
- ⬜ **FULL DEMO RUN (3-5x)**
  - Run complete demo script end-to-end
  - Identify and fix issues same day
  - Record performance metrics
  - Time each component

- ⬜ **Post-Rehearsal Debrief**
  - Team review of rehearsal
  - Document lessons learned
  - Make final adjustments
  - Prepare contingency plan

- ⬜ **Demo Day Prep**
  - Set up demo environment (laptop, projector, backup)
  - Brief all team members on roles
  - Prepare backup demo (pre-recorded video)
  - Prepare demo notes & Q&A responses

### Saturday-Sunday, Nov 20 (FINAL PREP)
- ⬜ **Final Checks**
  - Verify all systems operational (9:00 AM)
  - Do quick smoke test of demo scenarios (9:30 AM)
  - Prepare demo laptop (minimize distractions)
  - Brief team on demo day schedule

- ⬜ **Rest & Preparation**
  - Get good sleep
  - Review demo script one more time
  - Prepare for Q&A

**Week 3 Success Criteria:**
- ✅ Dress rehearsal (Fri) successful (≥90% scenarios work)
- ✅ Demo script finalized and timed
- ✅ All tests passing
- ✅ Performance meets targets (p95 < 5 sec)
- ✅ Team rehearsed and confident
- ✅ Contingency plan documented

**Week 3 Contingencies:**
- If dress rehearsal fails → Work overnight to fix (Fri-Sat)
- If agent hallucinates → Add guardrails Friday
- If performance slow → Cache common queries Friday
- If data issues found → Clean data Friday
- If tech issue unsolvable → Use backup pre-recorded demo

---

## Demo Day: Saturday, November 21, 2026 🎯

### Pre-Demo (7:00 AM - 8:45 AM)

- **7:00 AM:** Team arrives, set up demo environment
- **7:15 AM:** Verify all systems operational (MySQL, API, Streamlit)
- **7:30 AM:** Run smoke test (quick scenario)
- **8:00 AM:** Brief team on demo flow and roles
  - **Agent Developer:** Execute demo (primary operator)
  - **Tech Lead:** Technical support (backup)
  - **Data Engineer:** Monitor DB & API (backup)
  - **Product Owner:** Customer narrative & Q&A
- **8:30 AM:** Final preparations, mental focus
- **8:45 AM:** Ready for judges

### Demo Time (9:00 AM - 9:15 AM)

**Demo Script (5-10 minutes total):**
1. **Introduction** (1 min)
   - PO introduces team and ShiokMart problem
   - "We built an AI agent to help customers with Q&A and returns"

2. **Scenario 1: Customer Inquiry** (2-3 min)
   - Agent Developer: "Customer asks about order 001"
   - Query: "What's the status of my order?"
   - Expected: Agent retrieves order data, returns status ✅

3. **Scenario 2: Returns & Refunds** (2-3 min)
   - Agent Developer: "Customer asks about return/refund"
   - Query: "Can I return my item and get a refund?"
   - Expected: Agent checks return policy, shows refund info ✅

4. **Scenario 3: Data Grounding** (1-2 min)
   - Agent Developer: "Show that agent grounds in data"
   - Query: "How much will my refund be?"
   - Expected: Agent cites specific refund amount from DB ✅

5. **Q&A** (2-3 min)
   - Judges ask questions
   - Team answers based on DECISIONS.md & ARCHITECTURE.md

### Post-Demo (9:15 AM - 10:00 AM)

- Judges review documentation
- Team available for follow-up questions
- Pack up demo setup

---

## Milestone Dependencies

```
Week 1 Complete ─┐
                 ├─→ Week 2: Integration ─┐
                 └─→ API Cost Tracking    │
                                          ├─→ Week 3: Polish ─┐
Database Ready ──────────────────────────→─────────────┘     │
                                                              ├─→ DEMO DAY
Architecture Done ─────────────────────→─────────────────────┘
                                      
Tests Passing ──→ Deploy (Sat 21 Nov)
```

---

## Critical Path

**Items that could delay demo:**

1. **Agent not grounding in data** → Risk to demo requirement #2
2. **MySQL performance issues** → Risk to response time
3. **Guardrails not working** → Risk to demo requirement #3
4. **API cost overrun** → Risk to project viability
5. **Demo scenario failures** → Risk to demo execution

**Mitigation:**
- Daily standups during Weeks 2-3
- Test each critical item daily
- Plan contingencies
- Don't add new features after Wed 19 Nov

---

## Dates & Deadlines

| Date | Item | Owner | Status |
|------|------|-------|--------|
| Nov 8 | Docs reorganization complete | Tech Lead | 🟡 In progress |
| Nov 10 | Demo script draft | PO | ⬜ Pending |
| Nov 12 | End-to-end tests passing | Tech Lead | ⬜ Pending |
| Nov 15 | Performance baseline | Tech Lead | ⬜ Pending |
| Nov 19 | Final tests passing | Tech Lead | ⬜ Pending |
| Nov 19 | Dress rehearsal ✅ | All | ⬜ Pending |
| Nov 21 | **DEMO DAY** 🎯 | All | ⬜ TBD |

---

## Success Criteria by Phase

### Week 1 ✅
- [x] Architecture documented
- [x] Database designed
- [x] Team standards established
- [x] Repository organized

### Week 2 (In Progress)
- [ ] Agent workflow implemented
- [ ] Tools all functional
- [ ] 80%+ of demo scenarios work
- [ ] Tests passing

### Week 3 (Pending)
- [ ] 100% of demo scenarios work
- [ ] Performance meets targets
- [ ] Dress rehearsal successful
- [ ] Team confident

### Demo Day 🎯
- [ ] Demo executes flawlessly
- [ ] Judges impressed
- [ ] Questions answered well
- [ ] Agent responds correctly to all scenarios

---

## Post-Demo (Week 4+)

### Immediate (Sat Evening - Sun)
- [ ] Celebrate! 🎉
- [ ] Take team photo
- [ ] Document demo feedback

### Short-term (Mon-Fri)
- [ ] Collect feedback from judges
- [ ] Document lessons learned
- [ ] Update DECISIONS.md with post-demo findings
- [ ] Archive demo artifacts

### Medium-term (Future)
- [ ] ADR-007: Vector search for labels
- [ ] Feature enhancements (auth, approvals, etc.)
- [ ] Prepare paper/presentation
- [ ] Share learnings with next cohort

---

## Risk & Contingency Timeline

| Risk | Week | If Detected | Contingency |
|------|------|-------------|-------------|
| Agent hallucination | W2 | Add guardrails | Implement output validator |
| DB connection fails | W2 | Implement retry | Add connection pooling |
| Performance slow | W2 | Profile & optimize | Add caching, optimize prompts |
| Demo script broken | W3 | Fix scenarios | Rewrite script, reduce complexity |
| Dress rehearsal fails | W3 Fri | Work overnight | Contact organizers if needed |
| Tech fails day-of | Sat 21 | Manual intervention | Use pre-recorded video backup |

---

## Team Communication During Timeline

**Daily Standups (Mon-Sat, Weeks 2-3):** 9:00 AM
- What did you do yesterday?
- What's your focus today?
- Any blockers?

**Weekly Planning (Fridays):** 4:00 PM
- Week recap
- Next week priorities
- Risk review

**Demo Prep Meetings (Thu-Fri, Week 3):** As needed
- Rehearsal debriefs
- Final tweaks
- Contingency planning

---

**Version:** 0.1  
**Status:** Active (Weeks 2-3 in progress)  
**Last Updated:** 2026-11-08  
**Next Update:** 2026-11-12 (Weekly)  
**Owner:** Tech Lead  
**Related Docs:** [TEAM_CHARTER.md](./TEAM_CHARTER.md), [RISK_LOG.md](./RISK_LOG.md), [AGENTS.md](../../AGENTS.md)

---

**DEMO DAY COUNTDOWN:**
```
Week 1: ✅ Complete (Foundation)
Week 2: 🟡 In Progress (Integration)
Week 3: ⬜ Ready to start (Polish)
Demo:   ⬜ Sat 21 Nov, 9:00 AM 🎯
```

**Let's Build Something Great! 🚀**
