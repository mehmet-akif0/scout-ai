"""Example deals: Flai (portfolio follow-on), Ironloop (new seed) and HAPTOS (pre-seed).

Each company is loaded with a full profile, founders, rounds, signals and risks, competitors, sources,
deal terms, a VC case-study memo and IC questions, so every fund feature can be shown on real companies.
Facts come from public sources as of December 2026; deal figures are the scout's assumptions, marked (est.).
Everything is tagged "example" and can be deleted like any other company.
"""
from __future__ import annotations

import json

from . import brief, cvc, funding, market, pipeline, repo, returns, templates
from .db import now_iso

TAG = "example"
COLLECTION = "ScoutAI – example memos"

# ---------------------------------------------------------------------------------------------------------------
# Memos, in the VC case-study format (VERDICT lines become coloured verdicts)
# ---------------------------------------------------------------------------------------------------------------

FLAI_MEMO = """## Situational overview
- Flai, a fund portfolio company, sells an AI-native CRM and voice agents to US car dealerships (revenue up ~20x in 12 months; ~50,000 appointments booked per month)
- Raised a $27M Series A led by Base10 Partners in October 2026, one year after its $4.5M seed (First Round Capital lead, the fund participating); total raised ~$33M:
  - The fund was not named among Series A participants (Toyota Ventures, First Round, YC, Friedkin Group, Findlay Automotive)
  - Assumed seed check of $300K for ~1.5%, diluted to ~1.2% after the Series A (est.)
  - A Series B is likely within 12–18 months; holding ~1.2% at an assumed $60M raise would take ~$720K (est.)
## Recommendations
- **Reserve ~$720K for our Series B pro-rata, conditional on an auto division pilot starting first:**
  - ✔ Best traction in the portfolio and a customer-driven cap table (dealer groups invested in the A)
  - ✔ Strategic fit: the parent's auto division runs dealers and service points for major brands
  - ✔ Skipping a second consecutive round would send a negative signal and end our seat at the table
    - Follow-on dollars return less than seed dollars (see exit analysis), so the pilot must carry part of the case
  - ✘ Absolute ARR is undisclosed; "20x" is measured off an unknown base and needs diligence
- **Exit in 4–5 years at an expected ~$1.2B ($0.8–2.0B) strategic sale. Follow-on tranche: MOIC ~2.3x (1.5–3.8x), IRR ~22% (11–39%) (est.):**
  - Dealer software is consolidating and incumbents need an AI-native front end
  - Potential strategic buyers: dealer management system (DMS) vendors, OEMs, auto marketplaces
    - IPO is less likely at this scale; a strategic sale is the base case
VERDICT: Market | green | Large, legacy-software market; the AI-native window is open now
- Dealerships still run on decades-old systems; Flai notes one of the largest vendors started before the car was invented
- 70% of customers who reach a dealer's voicemail contact a competitor within 30 minutes:
  - Every missed call is lost sales or service revenue, so ROI is easy to prove
- Voice AI reached near-human fluency in 2025, making 24/7 agents viable
- Crowded field: Toma (YC, a16z, $17M) and several voice-AI vendors; legacy IVR players are adapting
VERDICT: Traction | orange | Hyper-growth with real usage; base and retention need verification
- Revenue ~20x in 12 months; ~50,000 sales and service appointments per month
- More than 10 of the top 50 US dealer groups are customers
- Two dealer groups (Friedkin, Findlay) and Toyota Ventures invested in the Series A:
  - A strong customer-conviction signal
- Product expanded from a phone agent to an AI-native CRM for both the sales floor and the service drive:
  - Need ARR, net revenue retention and logo churn by cohort before committing
VERDICT: Margins | orange | Lean team; voice-compute and onboarding costs are the watch items
- Team grew from 3 people at seed to ~40 after the Series A
- Integrates with major dealership systems (e.g. Tekion) within about ten days, which keeps onboarding light
- Model inference and telephony costs scale with call volume (est.); gross margin trend is a key diligence ask
VERDICT: Organizational | green | Founders with direct voice-AI and data experience
- CEO Ari Polakof and co-founder Alen Polakof come from HappyRobot (voice AI); Juan Alzugaray is a former Netflix data scientist; founded at Y Combinator
- Built the first product inside a dealership service bay and visited ~400 dealerships early on:
  - Next gap: a senior enterprise sales leader for top-50 dealer groups
VERDICT: Strategic fit | green | Clearest mobility link in the portfolio after DC Connected
- Pilot a localized Flai agent across the auto division's service network (appointments, recall campaigns):
  - The parent becomes Flai's first non-US reference customer
  - Flai (sales and booking) pairs with DC Connected (service diagnostics) to cover the full dealer workflow
- The parent's EV charging network is another customer-contact layer for the same agents
VERDICT: Forward Plans | green | Warrants a conversation with leadership on international expansion
- Invest aggressively in product and engineering to become the system dealerships run on
- Expand within top-50 US dealer groups
- Grow outbound campaigns and service re-engagement
- Open question: appetite to localize for Europe and Türkiye
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Expect strategic multiples above public vertical SaaS
- Public vertical software trades at ~4–6x forward revenue (est.)
- Auto-retail software has strategic precedent: Brookfield took CDK Global private in 2022 (~$8B deal)
- Assumed path: Series B at ~$400M post-money, exit at ~$1.2B ($0.8–2.0B) in 4–5 years (est.):
  - Follow-on tranche: $720K buys ~0.18%, diluted to ~0.135% at exit = ~$1.6M ($1.1–2.7M)
  - MOIC ~2.3x (1.5–3.8x); IRR ~22% (11–39%) over ~4 years
  - Whole position (seed + follow-on, ~$1.0M): ~0.9% at exit = ~$10.8M, ~10x (est.)
VERDICT: Timing | gray | Exit in 4–5 years; the AI-native CRM category is still forming
- Category leaders typically emerge two to three rounds after the Series A
- Incumbent DMS vendors are more likely to buy than build an AI front end
VERDICT: Strategic buyers | gray | Strong group of potential acquirers
- DMS incumbents: CDK Global, Reynolds and Reynolds, Tekion
- OEMs: Toyota (already an investor through Toyota Ventures)
- Auto marketplaces: Cox Automotive
- CRM platforms: Salesforce, HubSpot
- Wildcard: large dealer groups building in-house platforms"""

IRONLOOP_MEMO = """## Situational overview
- Ironloop (New York, founded 2025) builds OT security and compliance software that runs inside the plant fence: on-prem, air-gapped or hybrid
- Co-founders Josh Ross (CEO) and Jake Fine met at Penn; go-to-market is led by Megan Saunders, formerly at the Defense Innovation Unit (DIU)
- Early signals: emerged from stealth in 2026; Transit Tech Lab 2026 cohort and Industry 4.0 Accelerator; Ignition Technology Provider since November 2026; first investment of Red Glass Ventures, a new $150M physical-AI fund:
  - Josh Ross spoke at our fund's AI Studio meetup at Timo Kilp's invitation, so the relationship already exists
  - Assumed seed round of ~$6M at ~$30M post-money (est.)
  - Proposed fund check: $500K for ~1.7% (est.)
## Recommendations
- **Invest $500K in the seed alongside a lead, paired with a design-partner pilot at one of our plants:**
  - ✔ OT security is the missing layer of our industrial-AI thesis: every Archimetis or Omen deployment connects more plant equipment
  - ✔ The parent is a natural first customer: steel mills, port operations, renewable assets, equipment division
  - ✔ Strategic exits are proven: industrial groups keep buying OT security companies
  - ✘ Crowded category (Nozomi, Claroty, Dragos), with IT security vendors moving in; differentiation has to hold
  - ✘ Revenue and customer count are undisclosed
- **Exit in 5–7 years at an expected ~$600M ($300M–1.0B) strategic sale. MOIC ~10x (5–17x); IRR ~47% (31–60%) (est.):**
  - Industrial automation majors have bought OT security three times since 2023
  - Potential buyers: automation majors, IT security platforms, industrial conglomerates
    - IPO unlikely for a category this specialized; strategic sale is the base case
VERDICT: Market | green | Growing market; AI makes attacks on plants cheaper and faster
- Plants, grids and water systems are increasingly connected while their security has lagged
- Example the founder cites: attackers remotely switched the refrigeration in hundreds of French supermarkets into defrost mode overnight
  - Those fridges run on internet-connected industrial controllers
- Seed capital is pouring into AI-era security: $855M across 150+ seed rounds by mid-2026 (Crunchbase)
- Target sectors: manufacturing, energy, defense, oil and gas, life sciences
VERDICT: Traction | orange | Early; credible signals, revenue still to verify
- Generating revenue per PitchBook; customer names are not public
- Ignition Technology Provider status places Ironloop inside a widely used industrial automation ecosystem
- Selected for Transit Tech Lab 2026, a route to public infrastructure pilots:
  - Need: number of paid deployments, average contract value, sales cycle length, pilot-to-paid conversion
VERDICT: Margins | green | Pure software, on-prem, fast to deploy
- On-prem deployment in under one hour, built for constrained and air-gapped environments
- Collects OT asset configurations continuously; drift and compliance monitoring cuts audit prep from days to hours (company claim)
- No hardware in the product, so gross margins should track enterprise software at scale (Nozomi reported >70%)
VERDICT: Organizational | green | Engineering-heavy founders, defense-grade go-to-market
- Founders built software for safety-critical autonomous vehicles and took real-time sensing hardware to production
- Megan Saunders (ex-DIU) brings government and critical-infrastructure buyers:
  - Gap: OT field engineers with plant credibility
VERDICT: Strategic fit | green | Directly usable across the parent's plants and assets
- Pilot at a steel mill: OT asset inventory and configuration drift monitoring
- Expand to energy sites and port operations
- Fits the fund's AI agenda
VERDICT: Forward Plans | green | Clear plan; warrants a deeper look at the sales motion
- Convert design partners into paid deployments across target sectors
- Deepen integrations with industrial platforms, starting with Ignition
- Build compliance reporting for industrial regulations (est.)
- Hire OT field engineers
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Strategic buyers pay up for OT security
- Mitsubishi Electric agreed to buy Nozomi Networks in September 2025, paying $883M for the 93% it did not own (~$1B value); Nozomi had a 33% revenue CAGR and gross margin above 70%
- Rockwell Automation acquired Verve and Honeywell acquired SCADAfence in 2023
- Assumed exit of ~$600M ($300M–1.0B) in 5–7 years (est.):
  - ~1.7% at entry, diluted to ~0.85% at exit
  - MOIC ~10x (5–17x); IRR ~47% (31–60%) over ~6 years
VERDICT: Timing | gray | Exit in 5–7 years; category consolidation is already under way
- Industrial automation vendors are buying security instead of building it
- IT security platforms are pushing into OT, raising competition and acquirer demand at the same time
VERDICT: Strategic buyers | gray | Strong group of potential acquirers
- Industrial automation: Rockwell Automation, Honeywell, Siemens, Mitsubishi Electric, Schneider Electric
- IT security platforms moving into OT: Palo Alto Networks, Fortinet, Cisco
- Industrial software: Inductive Automation (Ignition ecosystem)
- Wildcard: industrial conglomerates building in-house security arms"""

HAPTOS_MEMO = """## Situational overview
- HAPTOS Technology (Cambridge, UK) is building a flexible electronic skin that gives robots a sense of touch: 3D force (normal and shear), temperature, texture and slip, with customizable shape, size and sensing density
- Founding team: CEO Dr Zhuo Chen (Cambridge postdoc), CTO Dr Doğa Doğanay (PhD, METU), CSO Prof Tawfique Hasan (Cambridge), plus a materials engineer and a robotics engineer
- The research comes out of the ARIA-funded TERN programme; HAPTOS won second prize (£10K from Cambridge Innovation Capital) and the Audience Prize at Cambridge's Postdoc Venture Creation Challenge in November 2026:
  - Spin-out and IP licensing with the university are likely still in progress (est.)
  - Assumed pre-seed of ~$2M at ~$8M post-money (est.)
  - Proposed fund check: $250K for ~3.1% (est.)
## Recommendations
- **Invest $250K in the pre-seed and introduce HAPTOS to Lute as a hardware partner:**
  - ✔ Touch is the bottleneck we already backed in Lute; HAPTOS supplies the sensor layer underneath touch-based models
  - ✔ Rare commercial depth for a university team: the CTO spent eight years as a startup CTO taking conductive materials to market
  - ✔ A Turkish CTO opens a route to manufacturing partners and parent-company sites for pilots
  - ✘ Pre-revenue hardware; scaling e-skin manufacturing is hard and capital-intensive
  - ✘ Lute co-designs its own tactile sensors; HAPTOS must win as a supplier rather than compete
- **Exit in 6–8 years at an expected ~$300M ($150–600M) strategic sale. MOIC ~15x (7.5–30x); IRR ~47% (33–63%) (est.):**
  - Robot makers will need touch as robots move from caged cells to dexterous, shared work
  - Potential buyers: robot OEMs, gripper makers, humanoid companies, sensor majors
    - Pre-seed math depends on surviving to Series A; we size the check for that risk
VERDICT: Market | green | Physical AI needs touch; vision alone fails at contact
- Most robot models learn from vision, which says little about how hard to grip or when an object starts to slip
- HAPTOS targets industrial robotics first, then care, agriculture and surgery
- Labor shortages in manufacturing, retail and logistics keep pushing robot deployment
- Investor appetite is real: Lute raised $20M in 10 months for touch-based robot models
VERDICT: Traction | orange | Pre-revenue; technical and competition validation only
- Second prize and Audience Prize among seven finalists; challenge alumni have raised over £200M
- Working sensor with live 3D force mapping shown on the company site
- Research base: tactile sensors for slip detection in dexterous robots (Cambridge):
  - Need: a paid pilot with a robot integrator, sensor durability data, cost per square centimetre
VERDICT: Margins | orange | Unproven; depends on a low-cost printed manufacturing route
- The CTO's background in conductive inks and printed electronics points to a scalable printing process (est.)
- "Customizable" can turn into custom projects; a standard evaluation kit is needed first
VERDICT: Organizational | orange | Deep science team; a commercial lead is the gap
- Doğa Doğanay: PhD in materials science (METU); co-founded a conductive inks, pastes and adhesives startup in 2017 and served as its CTO for eight years until 2025; ~1,000 citations on nanowires, wearable electronics and triboelectric nanogenerators
- Zhuo Chen: PhD in chemistry; research on electronic skins, noses and eyes for robots
- Tawfique Hasan: professor at the Cambridge Graphene Centre; tactile sensors and 2D-material electronics:
  - Gap: a commercial co-founder or head of business development
VERDICT: Strategic fit | green | Completes the touch stack next to Lute
- HAPTOS skin plus Lute's tactile foundation models = hardware and intelligence for robot touch
- Pilot robots at the parent's logistics sites and auto division parts handling
- The equipment division's mining and construction customers as a later harsh-environment testbed
VERDICT: Forward Plans | green | Warrants a conversation on spin-out terms and first vertical
- Complete the spin-out and IP license; close the pre-seed
- Ship evaluation kits to robot integrators
- Prove durability and cost at volume
- Pick the first vertical (industrial pick-and-place is the likely start)
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Few direct comps; value depends on becoming the standard touch sensor
- Touch-based robotics is drawing capital (Lute: $20M within 10 months of founding)
- Assumed exit of ~$300M ($150–600M) in 6–8 years to a robotics or sensor strategic (est.):
  - ~3.1% at entry, diluted to ~1.25% at exit after three to four rounds
  - MOIC ~15x (7.5–30x); IRR ~47% (33–63%) over ~7 years
VERDICT: Timing | gray | Exit in 6–8 years; tied to dexterous and humanoid robot adoption
- Demand for touch rises as robots leave caged cells for shared, dexterous work
- Hardware exits usually follow proven volume production
VERDICT: Strategic buyers | gray | Strong group of potential acquirers
- Robot OEMs: ABB, FANUC, Universal Robots
- Gripper makers: Schunk, OnRobot
- Humanoid and dexterous-robot companies
- Sensor majors: TE Connectivity
- Wildcard: a robot foundation-model company (such as Lute) buying its hardware layer"""

# ---------------------------------------------------------------------------------------------------------------
# Companies
# ---------------------------------------------------------------------------------------------------------------

EXAMPLES = [
    {
        "label": "Portfolio follow-on",
        "profile": {
            "name": "Flai", "website": "https://www.useflai.com",
            "one_liner": "AI-native CRM and voice agents for US car dealerships",
            "description": "Flai answers every dealership call instantly, follows up on leads, runs service and recall "
                           "campaigns and books sales and service appointments. It started as an AI phone agent and "
                           "is now an AI-native CRM for both the sales floor and the service drive.",
            "sector": "Automotive AI", "geography": "United States", "stage": "Series A",
            "business_model": "B2B SaaS for car dealerships", "product": "AI voice agents and AI-native dealership CRM",
            "target_customers": "US car dealerships and dealer groups",
            "traction": "Revenue up ~20x in 12 months; ~50,000 appointments booked per month",
            "customers": "More than 10 of the top 50 US dealer groups", "employees": "~40",
            "total_raised": "~$33M", "last_round": "Series A, $27M (Oct 2026, Base10 Partners)",
            "why_now": "Voice AI reached near-human fluency in 2025; dealers still run on decades-old software",
            "notes": "The fund invested in the seed (Oct 2025). Open question: Series B pro-rata.",
            "tags": TAG,
        },
        "source": "https://dealroom.co/news/160361-flai-lands-27m-series-a-as-ai-dealership-software-books-50-000-appointme/",
        "founders": [
            ("Ari Polakof", "CEO & co-founder", None, "Previously at HappyRobot (voice AI); founded Flai at Y Combinator"),
            ("Alen Polakof", "Co-founder", None, "Previously at HappyRobot (voice AI)"),
            ("Juan Alzugaray", "Co-founder", None, "Former Netflix data scientist"),
        ],
        "rounds": [
            ("Seed", "2025-10", 4_500_000, "First Round Capital (lead), Meridian Ventures, Y Combinator, Innovation "
             "Endeavors, Liquid 2 Ventures, SV Angel",
             "https://techcrunch.com/2025/10/03/flai-is-the-latest-startup-bringing-ai-to-car-dealerships/"),
            ("Series A", "2026-10", 27_000_000, "Base10 Partners (lead), Toyota Ventures, First Round Capital, "
             "Y Combinator, Friedkin Group, Findlay Automotive",
             "https://dealroom.co/news/160361-flai-lands-27m-series-a-as-ai-dealership-software-books-50-000-appointme/"),
        ],
        "positives": [
            "Revenue grew ~20x in 12 months; ~50,000 appointments per month",
            "Dealer groups (Friedkin, Findlay) and Toyota Ventures invested in the Series A",
        ],
        "risks": [
            ("Absolute ARR is undisclosed; 20x growth is off an unknown base",
             "Company reports growth multiples only", "What is current ARR, NRR and logo churn by cohort?"),
            ("Crowded dealership voice-AI category", "Toma (YC, a16z, $17M) and legacy IVR vendors compete",
             "What is Flai's win rate against Toma?"),
        ],
        "questions": ["Would Flai localize an agent for a pilot with our auto division?"],
        "competitors": [("Toma", "Voice AI for car dealerships (YC, a16z, $17M)",
                         "Flai has expanded into a full AI-native CRM")],
        "status": "Pitched", "next_action": "Propose an auto division service-drive pilot before the Series B",
        "terms": {"check": 720_000, "post_money": 400_000_000, "round_size": 60_000_000, "dilution_pct": 25,
                  "years": 4, "exit_low": 800_000_000, "exit_base": 1_200_000_000, "exit_high": 2_000_000_000},
        "memo_title": "Flai (portfolio follow-on)", "memo": FLAI_MEMO,
        "sources": [("TechCrunch, seed", "https://techcrunch.com/2025/10/03/flai-is-the-latest-startup-bringing-ai-to-car-dealerships/"),
                    ("Fund investment note", "https://techcrunch.com/2025/10/03/flai-is-the-latest-startup-bringing-ai-to-car-dealerships/"),
                    ("Dealroom, Series A", "https://dealroom.co/news/160361-flai-lands-27m-series-a-as-ai-dealership-software-books-50-000-appointme/"),
                    ("Auto division", "https://www.useflai.com/")],
        "ic": [
            ("Why put more money in at a much higher price instead of keeping the seed stake?",
             "Skipping a second round would signal weak conviction and lose our seat; the follow-on is sized to hold "
             "~1.2% and is conditional on an auto division pilot, which is where the strategic return comes from."),
            ("The follow-on only returns ~2.3x. Why is that good enough?",
             "It is not good enough on its own: the case is the whole position (~10x on ~$1.0M, est.) plus the pilot. "
             "Without the pilot we should take only part of the pro-rata."),
            ("What stops CDK, Reynolds or Tekion from building this?",
             "They might, but incumbents tend to buy AI front ends; Flai integrates with Tekion in ~10 days and has dealer "
             "groups on its cap table. Diligence: win rate against incumbents' own AI features."),
            ("Is 20x growth real?",
             "Not in the record yet: only the multiple is public. Ask for ARR, NRR and cohort churn before committing."),
            ("Who buys Flai and at what price?",
             "DMS vendors, OEMs (Toyota already invested), Cox Automotive or CRM platforms; expected ~$1.2B in 4–5 years "
             "(est.), with CDK's ~$8B take-private as category precedent."),
        ],
    },
    {
        "label": "New seed investment",
        "profile": {
            "name": "Ironloop", "website": "https://www.ironloop.com",
            "one_liner": "OT security and compliance software that runs inside the plant fence",
            "description": "Ironloop continuously collects OT asset configurations in plants, grids and water systems, "
                           "detects configuration drift and produces compliance evidence. It deploys on-prem, air-gapped "
                           "or hybrid, in under an hour.",
            "sector": "Industrial cybersecurity", "geography": "United States", "hq_city": "New York",
            "founded_year": "2025", "stage": "Seed", "business_model": "B2B software, on-prem",
            "product": "OT asset inventory, configuration drift and compliance monitoring",
            "target_customers": "Plants in manufacturing, energy, defense, oil and gas and life sciences",
            "traction": "Generating revenue (PitchBook); Ignition Technology Provider; Transit Tech Lab 2026",
            "why_now": "Plants are connecting more equipment while AI makes attacks cheaper and faster",
            "notes": "Founder Josh Ross spoke at our fund's AI Studio meetup at Timo Kilp's invitation.",
            "tags": TAG,
        },
        "source": "https://www.ironloop.com/",
        "founders": [
            ("Josh Ross", "CEO & co-founder", "University of Pennsylvania",
             "Built software for safety-critical autonomous vehicles"),
            ("Jake Fine", "Co-founder", "University of Pennsylvania",
             "Took real-time sensing hardware to production"),
            ("Megan Saunders", "Go-to-market lead", None, "Formerly at the Defense Innovation Unit (DIU)"),
        ],
        "rounds": [
            ("Seed", "2026", None, "Red Glass Ventures (first investment of its $150M physical-AI fund)",
             "https://www.wam.ae/en/article/c3ojt13-dubai-future-district-fund-backs-red-glass"),
        ],
        "positives": [
            "Ignition Technology Provider since November 2026",
            "Selected for Transit Tech Lab 2026 and the Industry 4.0 Accelerator",
        ],
        "risks": [
            ("Crowded OT security category", "Nozomi, Claroty and Dragos lead; IT security vendors are moving in",
             "What does Ironloop win on against Claroty in a head-to-head?"),
            ("Revenue and customer count are undisclosed", "Only 'generating revenue' is public",
             "How many paid deployments, at what contract value?"),
        ],
        "questions": ["Would Ironloop run a paid design-partner pilot at one of the parent's plants?"],
        "competitors": [("Nozomi Networks", "OT security; acquired by Mitsubishi Electric (~$1B, 2025)",
                         "Ironloop is on-prem and air-gap first, deployed in under an hour"),
                        ("Claroty", "OT and cyber-physical security platform", "Lighter, compliance-led entry point"),
                        ("Dragos", "OT threat detection and response", "Configuration drift and compliance focus")],
        "status": "Pitched", "next_action": "Ask Timo for an intro call with Josh Ross about a plant pilot",
        "terms": {"check": 500_000, "post_money": 30_000_000, "round_size": 6_000_000, "dilution_pct": 50,
                  "years": 6, "exit_low": 300_000_000, "exit_base": 600_000_000, "exit_high": 1_000_000_000},
        "memo_title": "Ironloop (new seed investment)", "memo": IRONLOOP_MEMO,
        "sources": [("Ironloop", "https://www.ironloop.com/"),
                    ("Ironloop blog", "https://www.ironloop.com/blog/securing-our-industrial-future"),
                    ("PitchBook", "https://pitchbook.com/profiles/company/1153016-65"),
                    ("Red Glass Ventures fund", "https://www.wam.ae/en/article/c3ojt13-dubai-future-district-fund-backs-red-glass"),
                    ("Crunchbase News", "https://news.crunchbase.com/cybersecurity/seed-trends-ai-security-startup-funding-2026/"),
                    ("SecurityWeek, Nozomi", "https://www.securityweek.com/mitsubishi-electric-to-acquire-nozomi-networks-for-nearly-1-billion/")],
        "ic": [
            ("Why would Ironloop beat Nozomi, Claroty and Dragos?",
             "Not proven yet: the angle is on-prem, air-gapped deployment in under an hour with compliance evidence built in. "
             "Diligence: head-to-head wins and pilot-to-paid conversion."),
            ("Is $30M post-money (est.) justified with undisclosed revenue?",
             "Only if paid deployments exist; the terms are assumptions. A 10x needs a ~$600M exit, which the Nozomi deal "
             "(~$1B) shows is reachable for a category leader."),
            ("Which parent-company business uses it first?",
             "A steel mill: OT asset inventory and drift monitoring, then energy sites and the port."),
            ("Is the team strong enough to sell to plants?",
             "Strong engineering and a defense-grade go-to-market lead (ex-DIU); the gap is OT field engineers with plant credibility."),
            ("Who are the buyers?",
             "Rockwell, Honeywell, Siemens, Mitsubishi Electric, Schneider, and IT platforms moving into OT; three OT security "
             "acquisitions by automation majors since 2023."),
        ],
    },
    {
        "label": "Pre-seed",
        "profile": {
            "name": "HAPTOS Technology", "website": "https://haptos.io",
            "one_liner": "Flexible electronic skin that gives robots a sense of touch",
            "description": "HAPTOS builds a flexible e-skin that senses 3D force (normal and shear), temperature, texture "
                           "and slip, with customizable shape, size and sensing density. The research comes out of the "
                           "ARIA-funded TERN programme at the University of Cambridge.",
            "sector": "Robotics / tactile sensing", "geography": "United Kingdom", "hq_city": "Cambridge",
            "founded_year": "2026", "stage": "Pre-seed", "business_model": "Hardware (sensor skins) for robot makers",
            "product": "Electronic skin with live 3D force mapping",
            "target_customers": "Industrial robotics first, then care, agriculture and surgery",
            "traction": "Pre-revenue; second prize and Audience Prize, Cambridge Postdoc Venture Creation Challenge (Nov 2026)",
            "why_now": "Physical AI needs touch; vision alone fails at contact",
            "notes": "CTO Doğa Doğanay is Turkish (PhD, METU). Natural partner for portfolio company Lute.",
            "tags": TAG,
        },
        "source": "https://haptos.io/",
        "founders": [
            ("Dr Zhuo Chen", "CEO", "PhD in chemistry", "Cambridge postdoc; research on electronic skins for robots"),
            ("Dr Doğa Doğanay", "CTO", "PhD in materials science, METU",
             "Co-founded a conductive inks startup in 2017 and was its CTO for eight years; ~1,000 citations"),
            ("Prof Tawfique Hasan", "CSO", None, "Professor at the Cambridge Graphene Centre"),
        ],
        "rounds": [],
        "events": [("2026-11", "Second prize and Audience Prize, Cambridge Postdoc Venture Creation Challenge",
                    "https://www.businessweekly.co.uk/posts/pitch-perfect-as-heart-technology-wins-university-of-cambridge-postdoc-venture-creation")],
        "positives": [
            "Working sensor with live 3D force mapping",
            "CTO has eight years of startup CTO experience taking conductive materials to market",
        ],
        "risks": [
            ("Pre-revenue hardware that is hard to manufacture at scale", "No volume production yet",
             "What is the cost per square centimetre at 10,000 units?"),
            ("Lute designs its own tactile sensors", "Lute's models are trained on its own touch hardware",
             "Would Lute buy HAPTOS skin as a supplier?"),
        ],
        "questions": ["Is the spin-out and IP licence with Cambridge complete?"],
        "competitors": [("Lute (in-house sensors)", "Portfolio company with its own tactile hardware",
                         "HAPTOS sells the sensor layer; Lute builds the models")],
        "status": "Shortlisted", "next_action": "Meet the founders and propose an intro to Lute",
        "terms": {"check": 250_000, "post_money": 8_000_000, "round_size": 2_000_000, "dilution_pct": 60,
                  "years": 7, "exit_low": 150_000_000, "exit_base": 300_000_000, "exit_high": 600_000_000},
        "memo_title": "HAPTOS Technology (pre-seed)", "memo": HAPTOS_MEMO,
        "sources": [("HAPTOS", "https://haptos.io/"),
                    ("Cambridge Enterprise, PVCC 2026", "https://www.enterprise.cam.ac.uk/news/pvcc-2026-semi-finalists-revealed/"),
                    ("Cambridge Graphene Centre, Doğa Doğanay", "https://www.graphene.cam.ac.uk/people/doga-doganay"),
                    ("Lute seed (Pulse 2.0)", "https://pulse2.com/lute-raises-20-million-to-give-robots-a-sense-of-touch-for-retail-and-logistics/")],
        "ic": [
            ("Why write a pre-seed check into hardware?",
             "Because touch is the bottleneck behind Lute, which we already backed; the check is small ($250K, est.) and "
             "sized for the risk of not reaching Series A."),
            ("Won't Lute just build its own sensors?",
             "It already co-designs them; HAPTOS has to win as a supplier. Diligence: would Lute buy skin from HAPTOS?"),
            ("Can it be manufactured cheaply?",
             "Not in the record yet: the CTO's printed-electronics background suggests a printing route. Need cost per cm² and durability data."),
            ("Who sells it?",
             "The gap: a deep science team with no commercial lead. Hiring a head of business development is a condition."),
            ("What is the exit?",
             "A robot OEM, gripper maker, sensor major or a robot foundation-model company; ~$300M in 6–8 years (est.)."),
        ],
    },
    {
        "label": "Pre-seed AI / Retail",
        "profile": {
            "name": "Replenit", "website": "https://replen.it",
            "one_liner": "AI decision engine for retail that turns customer signals into real-time, individualized decisions",
            "description": "Replenit is a Warsaw-based AI platform that helps enterprise retailers personalize "
                           "communication and decide in real time, with a focus on post-purchase revenue optimization. "
                           "Its flagship product Maestro is an AI CRM Manager that orchestrates millions of decisions "
                           "across lifecycle moments.",
            "sector": "AI / Retail Tech", "geography": "Europe", "hq_city": "Warsaw, Poland", "stage": "Pre-seed",
            "business_model": "B2B SaaS", "product": "AI Decision Engine with agents for replenishment, upsell, substitute, churn, winback and cross-sell",
            "target_customers": "Enterprise retailers and consumer brands (mid-market to enterprise)",
            "traction": "30+ enterprise retailers; L'Occitane reported 235% increase in post-purchase revenue; iBOOD attributes 6.3% of total revenue to Replenit",
            "customers": "30+ enterprise retailers", "employees": "Not disclosed", "founded_year": "2025",
            "total_raised": "$2.5M+", "last_round": "Pre-seed, $2.5M (Apr 2026, Movens Capital & Vastpoint)",
            "why_now": "Retailers face rising acquisition costs; AI adoption in retention is accelerating; first-mover advantage compounds",
            "notes": "Recommendation: CONSIDER. Enterprise retail adoption at pre-seed stage with quantified customer outcomes.",
            "tags": TAG,
        },
        "source": "https://techstartups.com/2026/04/13/replenit-raises-2-5m-in-funding-to-help-retailers-make-real-time-ai-decisions-that-drive-revenue",
        "founders": [
            ("Ilyas Kurklu", "Co-founder & CEO", None, "10+ years MarTech experience; previously at Insider"),
            ("Cenk Karacaev", "Co-founder & CRO", None, "5+ years MarTech, led initiatives across LATAM and Europe"),
            ("Caner Demir", "Co-founder & CMO", None, "Enterprise partnerships across CEE, Nordics, Spain"),
            ("Egemen Akdan", "Co-founder & CTO", None, "ML-backed replenishment technology"),
            ("Alp Karacaev", "Co-founder & CCO", None, "Not disclosed"),
            ("Omer Ozden", "Co-founder & CPO", None, "Not disclosed"),
        ],
        "rounds": [
            ("Pre-seed", "2026-04", 2_500_000, "Movens Capital & Vastpoint (co-lead), Logo Ventures, DigitalOcean Ventures, "
             "Finberg, Caucasus Ventures, Mati Staniszewski (CEO of ElevenLabs)",
             "https://techstartups.com/2026/04/13/replenit-raises-2-5m-in-funding-to-help-retailers-make-real-time-ai-decisions-that-drive-revenue"),
        ],
        "positives": [
            "30+ enterprise retailers at pre-seed, including L'Occitane and iBOOD",
            "L'Occitane reported 235% increase in post-purchase revenue",
            "ElevenLabs CEO Mati Staniszewski among investors",
            "Built on Google Cloud; 95% faster pipeline processing, 90% cost reduction (company-reported)",
        ],
        "risks": [
            ("Platform encroachment from Braze, Klaviyo, Salesforce",
             "Incumbents could build similar decisioning natively", "How far does retail-specific data depth extend Replenit's advantage?"),
            ("ARR and unit economics are undisclosed",
             "No revenue or retention figures are public", "Request ARR, NRR, gross margin and pilot-to-paid conversion"),
        ],
        "questions": ["Would Replenit share ARR and customer-level revenue data for diligence?"],
        "competitors": [
            ("Braze", "Customer engagement platform with native AI decisioning", "Replenit is a decision layer on top, not a campaign tool"),
            ("Klaviyo", "Email and SMS marketing automation", "Replenit adds individualized decisioning above Klaviyo"),
            ("Insider", "Growth management platform", "Replenit focuses on 1:1 decisioning vs. segment-based campaigns"),
        ],
        "status": "Shortlisted", "next_action": "Hold reference calls with L'Occitane, iBOOD, Gratis and Boyner",
        "terms": {"check": 300_000, "post_money": 15_000_000, "round_size": 2_500_000, "dilution_pct": 40,
                  "years": 5, "exit_low": 200_000_000, "exit_base": 500_000_000, "exit_high": 1_000_000_000},
        "memo_title": "Replenit (pre-seed)", "memo": """## Situational overview
- Replenit (Warsaw, founded 2025) is an AI decision engine for retail that turns customer signals into real-time, individualized retention decisions
- Six co-founders, CEO Ilyas Kurklu has 10+ years MarTech experience (previously at Insider)
- Raised a $2.5M pre-seed co-led by Movens Capital and Vastpoint; ElevenLabs CEO Mati Staniszewski among investors
  - Total raised: $2.5M+; earlier angel round led by Logo Ventures
## Recommendations
- **CONSIDER advancing to confirmatory diligence on customer results:**
  - ✔ 30+ enterprise retailers at pre-seed — a notable commercial starting point
  - ✔ L'Occitane reported 235% increase in post-purchase revenue (company-reported)
  - ✔ iBOOD attributes 6.3% of total revenue to Replenit (company-reported)
  - ✔ Strong investor syndicate: DigitalOcean Ventures, ElevenLabs CEO, regional VCs
  - ✘ ARR, revenue, retention and unit economics are not disclosed
  - ✘ Customer outcomes are company-reported, not independently verified
VERDICT: Market | green | Large retail martech market; AI-native decisioning window is open
- Retailers have run on the same segment-and-blast model for ~20 years; retention economics favour a new approach
- Enterprise martech stacks average 62 tools; 78% miss their ROI (per company citing Gartner, eClerx)
- Replenit positions as a decision layer above existing platforms (Braze, Salesforce, Klaviyo), reducing adoption friction
- Crowded field: Braze, Klaviyo, Insider, Bloomreach, Salesforce, Adobe all have or are building AI decisioning
VERDICT: Traction | orange | Impressive footprint for pre-seed; base and retention need verification
- 30+ enterprise retailers including L'Occitane, iBOOD, Beko, Estée Lauder, Orlen, Whirlpool, Mumzworld, e-bebek
- L'Occitane: +235% post-purchase revenue; iBOOD: 6.3% of total revenue attributed to Replenit
- Faith In Nature: 12.71% of total revenue from AI replenishment (company-reported)
- Growing 50% QoQ per careers page; Google Cloud case study reports 360% growth in one quarter
  - Need: ARR schedule, net revenue retention, customer-level breakdown, pilot vs. paid split
VERDICT: Margins | orange | SaaS model; cost structure and gross margin undisclosed
- B2B SaaS with enterprise sales motion; pricing not publicly available
- Built on Google Cloud (BigQuery, Gemini, TPUs); reported 90% cost reduction in pipeline processing
- No hardware; expect enterprise-level gross margins at scale
VERDICT: Organizational | green | Deep MarTech experience across six co-founders
- CEO Ilyas Kurklu: 10+ years MarTech, scaled Insider globally
- CRO Cenk Karacaev: enterprise sales across LATAM and Europe
- CMO Caner Demir: partnerships across CEE, Nordics, Spain
- CTO Egemen Akdan: ML-backed replenishment technology
  - Gap: CCO and CPO backgrounds not disclosed; Akdan's prior roles need diligence
VERDICT: Forward Plans | green | Clear expansion plan; US entry is the key milestone
- Expand product and AI research teams in Poland and the Netherlands
- Deepen platform integrations (Databricks, Salesforce, Klaviyo)
- Establish US commercial presence
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Martech exits range from mid-hundreds to billions
- Salesforce's pending acquisition of Braze signals strategic appetite for customer-engagement assets
- Martech platforms typically valued at 8-15x revenue in strategic acquisitions
- Assumed exit of ~$500M ($200M-$1B) in 5-7 years (est.)
VERDICT: Timing | gray | Early in category formation; 3-5 years before clear leaders emerge
- AI-native decisioning for retail is still forming as a category
- Incumbents are adding AI features but starting from campaign optimization, not individual-level decisioning
VERDICT: Strategic buyers | gray | CRM and engagement platforms most likely
- Salesforce, Adobe, SAP (potential acquirers of retail AI assets)
- Retail technology platforms seeking AI capabilities
- Marketing cloud companies expanding into decisioning""",
        "sources": [("TechStartups, pre-seed", "https://techstartups.com/2026/04/13/replenit-raises-2-5m-in-funding-to-help-retailers-make-real-time-ai-decisions-that-drive-revenue"),
                    ("EU-Startups, funding", "https://www.eu-startups.com/2026/04/warsaws-replenit-adds-e2-1-million-to-cart-to-build-an-ai-decision-engine-for-retail-backed-by-elevenlabs-co-founder"),
                    ("Google Cloud case study", "https://replen.it/reports/replenit-google-cloud-ai-decision-engine"),
                    ("Replenit platform", "https://www.replen.it/platform")],
        "ic": [
            ("Why invest in another martech company?",
             "Replenit is not a campaign tool — it is a decision layer. It sits above Braze, Klaviyo and Salesforce and makes "
             "individualized decisions. 30+ enterprise retailers at pre-seed is rare."),
            ("How defensible is this against incumbents adding AI?",
             "Incumbents optimize campaigns; Replenit makes per-customer decisions using purchase-level data. The moat builds "
             "as more retailers share data. Diligence: test against Braze Pro's native decisioning."),
            ("Are the customer results real?",
             "Company-reported only. L'Occitane (+235%) and iBOOD (6.3% of revenue) need direct reference calls to verify."),
            ("What is the revenue?",
             "Not disclosed. 30+ enterprise retailers and 50% QoQ growth suggest meaningful ARR, but diligence must confirm."),
        ],
    },
    {
        "label": "Pre-seed AI agents",
        "profile": {
            "name": "Mazed AI", "website": "https://www.mazed.ai",
            "one_liner": "Multimodal AI agent platform for voice and video workflows",
            "description": "Mazed AI is a multimodal AI agent platform that lets teams design, deploy and monitor agents "
                           "that talk and see across phone, web and video channels, with no code required. It combines "
                           "voice and video in AI agents, unlike voice-only competitors.",
            "sector": "AI / Enterprise Software", "geography": "Europe", "hq_city": "San Francisco / Amsterdam",
            "stage": "Pre-seed", "business_model": "B2B SaaS (subscription + usage-based)",
            "product": "Agent Canvas visual builder, 50+ connectors, one-click deployment to phone/web/video",
            "target_customers": "Customer support, sales, operations, L&D and recruiting teams",
            "traction": "Product live with self-serve sign-up and published pricing; commercial metrics not disclosed",
            "customers": "Not disclosed", "employees": "Not disclosed", "founded_year": "2025",
            "total_raised": "€130K", "last_round": "Angel, €130K (Nexrone & Westure Ventures)",
            "why_now": "Voice AI agents are growing but lack video; enterprise onboarding and support need multimodal agents",
            "notes": "Recommendation: CONSIDER. Real-time voice + vision is a differentiated position.",
            "tags": TAG,
        },
        "source": "https://www.mazed.ai",
        "founders": [
            ("Muhlis Olcay", "CEO", None, "Leading Mazed AI; enterprise SaaS background"),
        ],
        "rounds": [
            ("Angel", "2025", 130_000, "Nexrone, Westure Ventures", "https://www.mazed.ai"),
        ],
        "positives": [
            "Multimodal (voice + video) differentiation vs. voice-only competitors",
            "No-code Agent Canvas with 50+ pre-built connectors",
            "BYO-LLM and MCP-native architecture",
            "Published pricing with self-serve sign-up",
        ],
        "risks": [
            ("Very early: €130K angel capital, no disclosed customers",
             "Pre-revenue or very early revenue", "Need customer count, pipeline, and usage metrics"),
            ("Crowded voice-AI agent market",
             "Bland AI, Vapi, Retell AI, Synthflow all competing in voice agents",
             "What is the win rate and how sticky is video as a differentiator?"),
        ],
        "questions": ["Would Mazed AI share pilot metrics and usage data?"],
        "competitors": [
            ("Bland AI", "Voice-only AI agent platform", "Mazed adds video and visual capabilities"),
            ("Vapi", "Voice AI infrastructure", "Mazed is a full platform with no-code builder"),
            ("Synthflow", "No-code voice agents", "Mazed combines voice + video in one platform"),
        ],
        "status": "Shortlisted", "next_action": "Meet the founder and explore pilot opportunities",
        "terms": {"check": 100_000, "post_money": 5_000_000, "round_size": 1_000_000, "dilution_pct": 50,
                  "years": 7, "exit_low": 100_000_000, "exit_base": 250_000_000, "exit_high": 500_000_000},
        "memo_title": "Mazed AI (pre-seed)", "memo": """## Situational overview
- Mazed AI (San Francisco / Amsterdam, founded 2025) is a multimodal AI agent platform: voice + video in one system
- CEO Muhlis Olcay; €130K angel capital from Nexrone and Westure Ventures; planning a Pre-Seed round
- Product is live with self-serve sign-up, published pricing, and 50+ pre-built connectors
## Recommendations
- **CONSIDER for early-stage diligence — the multimodal angle is differentiated:**
  - ✔ Only platform combining voice and video agents in one no-code builder
  - ✔ BYO-LLM and MCP-native — avoids vendor lock-in and positions for the agentic wave
  - ✔ Published pricing signals product-market confidence
  - ✘ Very early: €130K capital, no disclosed customers or revenue
  - ✘ Solo founder (single key-person risk)
VERDICT: Market | green | Voice AI agents are a rapidly growing category; video adds a new dimension
- Voice AI agent platforms raised hundreds of millions in 2025-2026 (Bland AI, Vapi, Retell AI, Synthflow)
- Video adds screen-sharing, visual guidance, document review — use cases voice alone cannot serve
- Enterprise onboarding, L&D, recruiting and technical support all benefit from seeing + speaking
VERDICT: Traction | orange | Product live but commercial metrics are not yet public
- Product is deployed and available for self-serve sign-up
- Published pricing: $29/mo Starter, $99/mo Pro, $299/mo Business, Enterprise custom
- Agent Canvas builder, 50+ connectors, one-click deployment to phone/web/video
  - Need: active users, completed agent sessions, revenue, pipeline
VERDICT: Margins | orange | SaaS + usage hybrid; cost structure depends on LLM and telephony spend
- Subscription + usage-based pricing (per minute for voice/video)
- BYO-LLM reduces inference cost risk; customers bring their own models
- Expect typical SaaS gross margins at scale if usage pricing covers variable costs
VERDICT: Organizational | orange | Solo founder; needs to build a team
- Muhlis Olcay as CEO is the core team
- Enterprise SaaS background fits the product, but solo founder is a key risk
  - Gap: CTO, head of sales, early engineering hires
VERDICT: Forward Plans | green | Clear product vision; execution depends on fundraise
- Complete the Pre-Seed round to hire core team
- Build enterprise pipeline with multimodal use cases
- Expand connector ecosystem and agent templates
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Voice AI platforms command premium valuations
- Bland AI valued at $150M+ after recent funding; Vapi at $500M+
- Assumed exit of ~$250M ($100M-$500M) in 6-8 years (est.)
VERDICT: Timing | gray | Very early; 2-3 years to product-market fit, then growth
- Voice AI is mainstream; video AI agents are still emerging
- First-mover advantage in multimodal agents could be significant
VERDICT: Strategic buyers | gray | Contact center, CRM and enterprise software platforms
- Salesforce, Zendesk, ServiceNow (need AI agent capabilities)
- Communication platforms: Twilio, Vonage, RingCentral
- Collaboration platforms seeking AI-native features""",
        "sources": [("Mazed AI", "https://www.mazed.ai"),
                    ("Mazed AI pricing", "https://www.mazed.ai/pricing")],
        "ic": [
            ("Why invest at €130K angel stage?",
             "The multimodal differentiator is real: no other platform combines voice + video agents. Early entry means "
             "maximum ownership. The check is sized for the risk."),
            ("Is video actually needed in AI agents?",
             "Yes — enterprise onboarding, technical support, recruiting interviews and L&D all require visual context. "
             "Voice-only agents cannot guide someone through a screen or review a document."),
            ("Solo founder risk?",
             "Real concern. Diligence: who else is committed to join? A CTO hire before the Pre-Seed close would de-risk."),
        ],
    },
    {
        "label": "Seed AI consumer apps",
        "profile": {
            "name": "Boby.ai", "website": "https://boby.ai",
            "one_liner": "AI-native mobile app studio for music, video and roleplay chat",
            "description": "Boby.ai is an Istanbul-based AI-native mobile app studio that builds consumer apps "
                           "for creating music, video and chat content with generative AI. Its flagship Mozart AI "
                           "has 2.5M+ downloads.",
            "sector": "AI / Consumer Apps", "geography": "Europe", "hq_city": "Istanbul, Turkey",
            "stage": "Seed", "business_model": "B2C (freemium / in-app purchases)",
            "product": "Mozart AI (song generator, 2.5M+ downloads), Scriptly (AI HD movie maker), Dream Mate (roleplay chat), Xart (image/video templates)",
            "target_customers": "Consumers who want to create music, video and chat content without professional skills",
            "traction": "Mozart AI: 2.5M+ downloads; Scriptly 4.7/5, Mozart 4.3/5, Dream Mate 4.2/5",
            "customers": "2.5M+ downloads (Mozart AI)", "employees": "~10-19", "founded_year": "2023",
            "total_raised": "$1.5M+", "last_round": "Seed, $1.25M (Apr 2025, London Venture Partners lead) + Revo Capital follow-on",
            "why_now": "GenAI moving from enterprise to consumer mobile; mobile is the primary gateway to AI access",
            "notes": "Recommendation: CONSIDER. Consumer pull on a small capital base, gaming-native team, multi-app portfolio. Revo Capital Fund III.",
            "tags": TAG,
        },
        "source": "https://boby.ai",
        "founders": [
            ("Gökçe Nur Oğuz", "Co-founder & CEO", None, "Co-founded Playable Factory and Fabrika Games"),
            ("Onur Olgun", "Co-founder", None, "Not disclosed"),
            ("Berat Oğuz", "Co-founder", None, "Not disclosed"),
        ],
        "rounds": [
            ("Seed", "2025-04", 1_250_000, "London Venture Partners (lead), Diffusion Capital Partners, F4 Fund",
             "https://boby.ai"),
            ("Seed extension", "2025-07", 250_000, "Revo Capital", "https://boby.ai"),
        ],
        "positives": [
            "Mozart AI: 2.5M+ downloads with strong ratings (4.3/5)",
            "Multi-app portfolio strategy spreads risk across categories",
            "Gaming-native founding team (Playable Factory, Fabrika Games)",
            "Revo Capital (Fund III) investment signals institutional backing",
        ],
        "risks": [
            ("Consumer AI apps face high churn and low LTV",
             "AI music and video generators are commoditizing quickly", "What is D30 retention, monthly active users, and revenue per user?"),
            ("Revenue and monetization not disclosed",
             "Downloads are vanity metrics without revenue data", "Need IAP revenue, subscriber count, and paywall conversion"),
        ],
        "questions": ["Would Boby.ai share app revenue data and retention metrics?"],
        "competitors": [
            ("Suno AI", "AI music generation (web-first)", "Boby.ai is mobile-native with a multi-app studio approach"),
            ("Udio", "AI music generation", "Boby.ai targets casual creators with simpler UX"),
            ("Luma AI", "AI video generation", "Boby.ai's Scriptly targets mobile-first video creation"),
        ],
        "status": "Shortlisted", "next_action": "Request app revenue data and meet the founding team",
        "terms": {"check": 200_000, "post_money": 10_000_000, "round_size": 1_500_000, "dilution_pct": 40,
                  "years": 5, "exit_low": 100_000_000, "exit_base": 300_000_000, "exit_high": 800_000_000},
        "memo_title": "Boby.ai (seed)", "memo": """## Situational overview
- Boby.ai (Istanbul, founded 2023) is an AI-native mobile app studio: music, video, and roleplay chat apps
- Co-founded by Gökçe Nur Oğuz (CEO, ex-Playable Factory and Fabrika Games), Onur Olgun and Berat Oğuz
- Flagship Mozart AI has 2.5M+ downloads; also runs Scriptly (video), Dream Mate (chat), Xart (templates)
- Raised $1.5M+: $1.25M seed led by London Venture Partners (Diffusion Capital, F4 Fund), plus Revo Capital follow-on
## Recommendations
- **CONSIDER for diligence — demonstrated consumer pull on a small capital base:**
  - ✔ 2.5M+ downloads for Mozart AI with 4.3/5 rating
  - ✔ Multi-app portfolio strategy: music, video, chat, templates — diversified bets on AI creation
  - ✔ Gaming-native team brings UA, retention, and monetization DNA
  - ✔ Institutional backing: London Venture Partners, Revo Capital Fund III
  - ✘ Revenue and monetization metrics are not disclosed
  - ✘ Consumer AI apps are commoditizing; churn may be high
VERDICT: Market | green | GenAI consumer apps are a large and fast-growing category
- Generative AI is moving from enterprise tools to consumer mobile apps
- Mobile is the primary gateway to AI for most users globally
- AI music generation is a new category: Suno AI, Udio, and others raised $100M+
- Video creation and AI chat/companion apps are adjacent growth categories
VERDICT: Traction | orange | Strong downloads, but revenue and retention are unverified
- Mozart AI: 2.5M+ downloads, 4.3/5 rating (App Store)
- Scriptly: 4.7/5 rating; Dream Mate: 4.2/5; multiple apps in market
- 5,679 LinkedIn followers
  - Need: MAU, DAU, D7/D30 retention, IAP revenue, subscriber count, ARPU
VERDICT: Margins | orange | Freemium model; AI inference costs vs. consumer willingness to pay
- Freemium with in-app purchases; pricing tiers per app
- AI inference (music generation, video generation) is compute-intensive
- Consumer AI apps typically see 2-5% conversion to paid; need to verify Boby.ai's conversion
VERDICT: Organizational | green | Gaming-native founders with UA and monetization expertise
- CEO Gökçe Nur Oğuz co-founded Playable Factory (playable ads) and Fabrika Games
- Gaming DNA translates directly: user acquisition loops, retention mechanics, IAP optimization
- Team of ~10-19 in Istanbul (cost-efficient talent base)
  - Gap: need a growth/marketing lead for US market expansion
VERDICT: Forward Plans | green | Multi-app studio model; expand winners, test new categories
- Scale Mozart AI as the flagship (music creation is trending)
- Expand Scriptly's video capabilities with new AI models
- Launch new apps in emerging AI content categories
- Explore US market entry
## Exit Valuation Analysis
VERDICT: Comparables and Valuation | gray | Consumer AI apps are valued on engagement and growth rate
- AI music apps are early category; valuations driven by growth, not revenue multiples
- Gaming studios with comparable downloads and engagement typically exit at $100M-$500M
- Assumed exit of ~$300M ($100M-$800M) in 4-6 years (est.)
VERDICT: Timing | gray | Early in category formation; 2-3 years to see category winners
- AI music and video creation are new categories still forming
- Winners will be determined by retention, not downloads
VERDICT: Strategic buyers | gray | Music, media and social platforms
- Spotify, Apple, TikTok (need AI creation tools)
- Gaming companies seeking AI-native studios
- Social platforms adding creation features""",
        "sources": [("Boby.ai", "https://boby.ai"),
                    ("Mozart AI, App Store", "https://apps.apple.com/app/mozart-ai-ai-song-generator/id6670283406"),
                    ("Revo Capital portfolio", "https://rfrevo.notion.site")],
        "ic": [
            ("Why invest in consumer AI when it is commoditizing?",
             "Distribution and retention are the moat, not the AI model. Boby.ai's gaming-native team knows UA and "
             "monetization. 2.5M+ downloads on $1.5M capital is capital-efficient consumer traction."),
            ("What is the revenue?",
             "Not disclosed. Need IAP revenue, subscriber count, ARPU and paywall conversion. Downloads alone are not enough."),
            ("How defensible is a multi-app studio?",
             "The studio model reuses tooling, UA channels, and learnings across apps. Gaming studios prove this works. "
             "Risk: each individual app is not very defensible, but the portfolio and speed of execution are."),
            ("Who are the exit buyers?",
             "Music platforms (Spotify), social/creator platforms (TikTok, Meta), gaming companies, or media conglomerates. "
             "AI-native creation studios will be attractive acquisition targets as the category matures."),
        ],
    },
]

# ---------------------------------------------------------------------------------------------------------------


def _memo_document(ex: dict) -> str:
    sources = " · ".join(f"[{t}]({u})" for t, u in ex["sources"])
    body = templates.format_verdicts(ex["memo"])
    return "\n".join([
        f"# VC Case Study – Investment Memo: {ex['memo_title']}",
        "_Prepared for the fund · VC case study format · facts from public sources as of "
        "December 2026 · figures marked (est.) are illustrative assumptions_", "",
        body.strip(), "", f"Sources: {sources}", ""])


def _store_ic(conn, sid: int, ex: dict) -> None:
    ts = now_iso()
    with conn:
        conn.execute("""INSERT INTO research_runs (startup_id, mode, provider, model, status, started_at, finished_at, notes)
                        VALUES (?,?,?,?,?,?,?,?)""",
                     (sid, "ic", "example", "prepared by scout", "succeeded", ts, ts,
                      json.dumps({"questions": [{"q": q, "a": a} for q, a in ex["ic"]], "sources": []})))


def load(conn) -> dict[str, int]:
    """Adds the example deals (skipping any already present). Returns {name: startup id}."""
    if not cvc.get_lens(conn):
        cvc.save_lens(conn, cvc.SAMPLE_PRESET)
    if templates.get_choice(conn) == "standard":
        templates.set_choice(conn, "case_study")
    ids: dict[str, int] = {}
    for ex in EXAMPLES:
        p = ex["profile"]
        dupes = repo.find_duplicates(conn, p["name"], p["website"])["exact"]
        if dupes:
            ids[p["name"]] = dupes[0]["id"]
            continue
        sid = repo.create_startup(conn, {k: p[k] for k in ("name", "website", "tags", "notes")}, origin="import")
        repo.update_startup(conn, sid, {k: v for k, v in p.items() if k not in ("name", "website", "tags", "notes")},
                            origin="import", claim_type="sourced_fact", source_url=ex["source"], verified=True)
        for name, role, edu, exp in ex["founders"]:
            repo.add_founder(conn, sid, name, role, edu, exp, claim_type="sourced_fact", source_url=ex["source"])
        for rnd, date_, amount, investors, url in ex["rounds"]:
            funding.add_round(conn, sid, rnd, date_, amount, "USD" if amount else None, investors, "sourced_fact", url)
        for date_, title, url in ex.get("events", []):
            funding.add_event(conn, sid, date_, title, "milestone", "sourced_fact", url)
        for text in ex["positives"]:
            repo.add_evidence(conn, sid, "positive", text, "sourced_fact", ex["source"])
        for text, basis, follow in ex["risks"]:
            repo.add_evidence(conn, sid, "risk", text, "user_note", basis=basis, follow_up=follow)
        for text in ex["questions"]:
            repo.add_evidence(conn, sid, "question", text, "user_note")
        for name, desc, diff in ex["competitors"]:
            market.add_competitor(conn, sid, name, description=desc, difference=diff)
        for title, url in ex["sources"]:
            repo.add_source(conn, sid, url, title)
        pipeline.set_status(conn, sid, ex["status"], "Example deal")
        pipeline.set_next_action(conn, sid, ex["next_action"], None)
        returns.save_terms(conn, sid, ex["terms"])
        brief.save_brief(conn, sid, _memo_document(ex))
        _store_ic(conn, sid, ex)
        ids[p["name"]] = sid
    existing = {c["name"]: c["id"] for c in repo.list_collections(conn)}
    cid = existing.get(COLLECTION) or repo.create_collection(
        conn, COLLECTION, "Example deals with VC case-study memos, deal terms and IC questions")
    repo.add_to_collection(conn, cid, list(ids.values()))
    return ids


def loaded(conn) -> bool:
    return any(repo.find_duplicates(conn, ex["profile"]["name"], ex["profile"]["website"])["exact"] for ex in EXAMPLES)
