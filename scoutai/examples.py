"""Borusan Ventures example deals: Flai (portfolio follow-on), Ironloop (new seed) and HAPTOS (pre-seed).

Each company is loaded with a full profile, founders, rounds, signals and risks, competitors, sources,
deal terms, a VC case-study memo and IC questions, so every fund feature can be shown on real companies.
Facts come from public sources as of December 2026; deal figures are the scout's assumptions, marked (est.).
Everything is tagged "example" and can be deleted like any other company.
"""
from __future__ import annotations

import json

from . import brief, cvc, funding, market, pipeline, repo, returns, templates
from .db import now_iso

TAG = "example, borusan-ventures"
COLLECTION = "Borusan Ventures – example memos"

# ---------------------------------------------------------------------------------------------------------------
# Memos, in the case-study format (VERDICT lines become coloured verdicts on screen)
# ---------------------------------------------------------------------------------------------------------------

FLAI_MEMO = """## Summary
- Flai is already in our portfolio. It sells an AI-native CRM and voice agents to US car dealerships, and revenue grew about 20x in 12 months. Dealers now book around 50,000 appointments a month through it.
- In October 2026 Flai raised a $27M Series A led by Base10 Partners, a year after its $4.5M seed. First Round Capital led the seed and we participated. Total raised is about $33M.
  - We weren't named among the Series A investors. Those were Toyota Ventures, First Round, YC, Friedkin Group and Findlay Automotive.
  - I'm assuming our seed check was $300K for about 1.5%, which the Series A diluted to about 1.2% (est.).
  - A Series B looks likely in the next 12 to 18 months. Keeping ~1.2% in an assumed $60M round would cost about $720K (est.).
## Recommendation
- **Reserve about $720K for our Series B pro-rata, but only if a Borusan Otomotiv pilot starts first.**
- Why I like it:
  - It has the best traction in our portfolio, and its customers are on the cap table. Two dealer groups put money into the A.
  - The fit with us is direct. Borusan Otomotiv runs 25 dealers and 46 service points for BMW, MINI and JLR in Türkiye.
  - Sitting out a second round in a row would look bad and would likely cost us our seat at the table.
- What worries me:
  - Follow-on money returns much less than our seed money did (see the exit section), so the pilot has to carry part of the case.
  - We don't know absolute ARR. The 20x figure is measured from a base nobody has disclosed, and that needs diligence.
- **Returns (est.): I assume a strategic sale in 4 to 5 years at around $1.2B, with a range of $0.8B to $2.0B. For the follow-on money alone that is about 2.3x MOIC (1.5x to 3.8x) and roughly 22% IRR (11% to 39%).**
  - An IPO seems less likely at this size, so I treat a strategic sale as the base case.
VERDICT: Market | green | Big, stuck on old software, and open right now
- Dealers still run on decades-old systems. Flai likes to point out that one of the largest vendors was founded before the car was invented.
- 70% of customers who hit a dealer's voicemail call a competitor within 30 minutes. Every missed call is lost revenue, so the ROI is easy to show.
- Voice AI got close to human fluency in 2025, which made round-the-clock agents realistic.
- It is a crowded field. Toma (YC, a16z, $17M) and several voice-AI vendors are competing, and the old IVR players are catching up.
VERDICT: Traction | orange | Fast growth, but we need the base and retention
- Revenue grew about 20x in 12 months, and dealers book around 50,000 sales and service appointments a month.
- More than 10 of the top 50 US dealer groups are customers.
- Friedkin, Findlay and Toyota Ventures investing in the Series A tells me customers believe in it.
- The product started as a phone agent and is now a CRM for both the sales floor and the service drive.
  - Before committing I'd want ARR, net revenue retention and logo churn by cohort.
VERDICT: Product and margins | orange | Lean team, but voice costs need watching
- The team went from 3 people at seed to about 40 after the Series A.
- It plugs into major dealership systems like Tekion in about ten days, so onboarding stays light.
- Model and telephony costs grow with call volume (est.). I'd ask for the gross margin trend in diligence.
VERDICT: Team | green | Founders who have done voice AI before
- CEO Ari Polakof and co-founder Alen Polakof come from HappyRobot, a voice-AI company. Juan Alzugaray was a data scientist at Netflix. They started Flai at Y Combinator.
- They built the first version inside a dealership service bay and visited around 400 dealerships early on.
  - The next hire I'd push for is a senior enterprise sales lead for the top-50 dealer groups.
VERDICT: Strategic fit | green | Our clearest mobility link after DC Connected
- We could pilot a Turkish-language Flai agent across Borusan Otomotiv's service network for appointments and recall campaigns. That would make Borusan Flai's first customer outside the US.
- Flai handles sales and booking and DC Connected handles service diagnostics, so together they cover most of a dealer's day.
- Borusan's "5" EV charging network (550+ points, 100,000+ customers) is another place the same agents could talk to customers.
VERDICT: Next steps for the company | green | Worth a conversation about going international
- They plan to invest heavily in product and engineering so dealers run their business on Flai.
- They want to grow inside the top-50 US dealer groups and do more outbound and service re-engagement.
- I don't know yet whether they'd localize for Europe and Türkiye. That's the question I'd ask first.
## Exit
VERDICT: Comparables | gray | Strategic buyers should pay more than public SaaS
- Public vertical software trades at around 4 to 6x forward revenue (est.).
- Auto-retail software has a precedent. Brookfield took CDK Global private in 2022 in a deal worth about $8B.
- I assume a Series B at about $400M post-money and an exit at about $1.2B ($0.8B to $2.0B) in 4 to 5 years (est.).
  - Our $720K follow-on buys about 0.18%, which dilutes to about 0.135% by exit. That is worth roughly $1.6M ($1.1M to $2.7M), so about 2.3x (1.5x to 3.8x) and 22% IRR (11% to 39%) over about four years.
  - The whole position, seed plus follow-on at about $1.0M, ends near 0.9% and about $10.8M, or roughly 10x (est.).
VERDICT: Timing | gray | 4 to 5 years, while the category settles
- Category leaders usually become clear two or three rounds after the Series A.
- The big DMS vendors are more likely to buy an AI front end than build one.
VERDICT: Possible acquirers | gray | Several natural buyers
- The DMS incumbents: CDK Global, Reynolds and Reynolds, Tekion
- Toyota, which already invested through Toyota Ventures
- Cox Automotive on the marketplace side
- CRM platforms such as Salesforce and HubSpot
- Long shot: a large dealer group building its own platform"""

IRONLOOP_MEMO = """## Summary
- Ironloop is a New York company founded in 2025. It sells OT security and compliance software that runs inside the plant itself, on-prem or fully air-gapped, rather than in the cloud.
- The founders, Josh Ross (CEO) and Jake Fine, met at Penn. Megan Saunders runs go-to-market and came from the Defense Innovation Unit.
- They came out of stealth in 2026 and have picked up a few useful signals since then. They were in the Transit Tech Lab 2026 cohort and the Industry 4.0 Accelerator, became an Ignition Technology Provider in November, and were the first check out of Red Glass Ventures' new $150M physical-AI fund.
  - We already know Josh. Timo Kilp invited him to speak at Borusan AI Studio Meetup'26 in Istanbul.
  - I'm assuming a ~$6M seed at ~$30M post (est.). A $500K check would get us about 1.7% (est.).
## Recommendation
- **Put $500K into the seed behind a lead investor, and run a design-partner pilot at one Borusan plant alongside it.**
- Why I like it:
  - It fills a hole in our industrial-AI thesis. Every Archimetis or Omen rollout puts more plant equipment on the network, and somebody has to secure it.
  - Borusan can be a real first customer, not just an investor. We have pipe mills in Türkiye and Houston, the Gemlik port, 937 MW of renewables and Borusan Cat's power systems business.
  - The exit path is already proven. Rockwell, Honeywell and Mitsubishi Electric have all bought OT security companies since 2023.
- What worries me:
  - The category is crowded. Nozomi, Claroty and Dragos are already established, and IT security vendors are moving in too. Ironloop has to show it is actually different.
  - We don't know revenue or customer count yet.
- **Returns (est.): I assume a strategic sale in 5 to 7 years at around $600M, with a range of $300M to $1B. That gives roughly 10x MOIC (5x to 17x) and about 47% IRR (31% to 60%).**
  - An IPO seems unlikely for a niche this specialized, so I treat a strategic sale as the base case.
VERDICT: Market | green | Growing, and AI is making plant attacks easier
- Factories, grids and water systems keep getting more connected, and their security hasn't kept up.
- Josh likes to bring up one case: attackers remotely flipped the fridges in hundreds of French supermarkets into defrost mode overnight. Those fridges ran on internet-connected industrial controllers.
- Investors have noticed. Per Crunchbase, AI-era security startups raised $855M across 150+ seed rounds by mid-2026.
- Target sectors are manufacturing, energy, defense, oil and gas, and life sciences.
VERDICT: Traction | orange | Early. Good signals, but revenue needs checking
- PitchBook lists them as generating revenue. Customer names aren't public.
- Being an Ignition Technology Provider puts them inside one of the most widely used industrial automation ecosystems.
- Transit Tech Lab could lead to public infrastructure pilots.
  - Before investing we'd need the number of paid deployments, average contract size, sales cycle length and how many pilots turn into paid contracts.
VERDICT: Product and margins | green | Software only, quick to install
- The company says it installs on-prem in under an hour, including in constrained and air-gapped sites.
- It keeps a running record of OT asset configurations and flags drift. They claim this cuts audit prep from days to hours.
- There's no hardware involved, so margins should look like enterprise software over time. For reference, Nozomi reported gross margins above 70%.
VERDICT: Team | green | Strong engineers, with a defense background in sales
- The founders previously built software for safety-critical autonomous vehicles and took real-time sensing hardware into production.
- Megan's DIU background should help with government and critical-infrastructure buyers.
  - The gap I see is OT field engineers, people plant managers already trust.
VERDICT: Strategic fit | green | We could use this ourselves
- Start with a pilot at a Borusan Pipe mill (Gemlik or Houston) covering OT asset inventory and configuration drift.
- If it works, extend it to Borusan EnBW's wind and storage sites and to Borusan Port.
- It also fits Borusan AI Studio's agenda. Cybersecurity was already on the program at Meetup'26.
VERDICT: Next steps for the company | green | Plan makes sense, but I'd dig into sales
- Turn design partners into paying customers.
- Go deeper on integrations with industrial platforms, starting with Ignition.
- Add compliance reporting for industrial regulations (est.).
- Hire OT field engineers.
## Exit
VERDICT: Comparables | gray | Strategic buyers pay well for OT security
- In September 2025, Mitsubishi Electric agreed to pay $883M for the 93% of Nozomi Networks it didn't already own, valuing the company at roughly $1B. Nozomi was growing revenue at 33% a year with gross margins above 70%.
- Rockwell bought Verve and Honeywell bought SCADAfence, both in 2023.
- My exit case (est.) is ~$600M in 5 to 7 years, with a range of $300M to $1B.
  - Our ~1.7% gets diluted to roughly 0.85% by exit.
  - That works out to about 10x MOIC (5x to 17x) and ~47% IRR (31% to 60%) over about six years.
VERDICT: Timing | gray | Consolidation has already started
- Automation vendors are buying security companies instead of building their own.
- IT security platforms are also pushing into OT. That means more competition, but also more potential buyers.
VERDICT: Possible acquirers | gray | Plenty of natural buyers
- Automation: Rockwell Automation, Honeywell, Siemens, Mitsubishi Electric, Schneider Electric
- IT security moving into OT: Palo Alto Networks, Fortinet, Cisco
- Industrial software: Inductive Automation, which owns Ignition
- Long shot: an industrial conglomerate building its own security arm"""

HAPTOS_MEMO = """## Summary
- HAPTOS Technology, based in Cambridge (UK), is building a flexible electronic skin that lets robots feel. It senses 3D force (both pressure and shear), temperature, texture and slip, and the shape, size and sensing density can be customized.
- The team is CEO Dr Zhuo Chen, a Cambridge postdoc, CTO Dr Doğa Doğanay, who did his PhD at METU, and CSO Prof Tawfique Hasan from Cambridge. A materials engineer and a robotics engineer round it out.
- The research came out of ARIA's TERN programme. In November 2026 HAPTOS won second prize (£10K from Cambridge Innovation Capital) and the Audience Prize at Cambridge's Postdoc Venture Creation Challenge.
  - The spin-out and IP licence with the university are probably still being worked out (est.).
  - I'm assuming a ~$2M pre-seed at ~$8M post (est.). A $250K check would get us about 3.1% (est.).
## Recommendation
- **Put $250K into the pre-seed and introduce HAPTOS to Lute as a hardware partner.**
- Why I like it:
  - We already backed touch through Lute. HAPTOS makes the sensor that touch-based models need underneath.
  - The CTO spent eight years as a startup CTO taking conductive materials to market. That kind of commercial experience is rare in a university team.
  - A Turkish CTO gives us an easy route to Turkish manufacturing partners and to Borusan sites for pilots.
- What worries me:
  - It's pre-revenue hardware. Scaling e-skin manufacturing is hard and expensive.
  - Lute designs its own tactile sensors, so HAPTOS has to win as a supplier rather than a competitor.
- **Returns (est.): I assume a strategic sale in 6 to 8 years at around $300M, with a range of $150M to $600M. That gives about 15x MOIC (7.5x to 30x) and roughly 47% IRR (33% to 63%).**
  - At pre-seed the math only works if they make it to a Series A, so I've sized the check for that risk.
VERDICT: Market | green | Physical AI needs touch, not just vision
- Most robot models learn from vision, and vision says little about how hard to grip or when something starts to slip.
- HAPTOS is going after industrial robotics first, then care, agriculture and surgery.
- Labour shortages in manufacturing, retail and logistics keep pushing companies toward robots.
- Investors are paying attention. Lute raised $20M within 10 months for touch-based robot models.
VERDICT: Traction | orange | Pre-revenue, validated by competitions so far
- They took second prize and the Audience Prize out of seven finalists. Alumni of the challenge have raised over £200M.
- The company site shows a working sensor with live 3D force mapping.
- The research base is Cambridge work on tactile sensors that detect slip in dexterous robots.
  - What I'd want next is a paid pilot with a robot integrator, durability data and a cost per square centimetre.
VERDICT: Product and margins | orange | Depends on cheap printed manufacturing
- The CTO's background in conductive inks and printed electronics suggests a printing process that could scale (est.).
- "Customizable" can easily turn into one-off projects. They need a standard evaluation kit first.
VERDICT: Team | orange | Deep science, missing a commercial lead
- Doğa Doğanay has a PhD in materials science from METU. He co-founded a conductive inks, pastes and adhesives startup in 2017 and was its CTO until 2025, and his work on nanowires and wearable electronics has about 1,000 citations.
- Zhuo Chen has a PhD in chemistry and works on electronic skins, noses and eyes for robots.
- Tawfique Hasan is a professor at the Cambridge Graphene Centre working on tactile sensors and 2D-material electronics.
  - The gap is a commercial co-founder or a head of business development.
VERDICT: Strategic fit | green | Fills in the touch stack next to Lute
- HAPTOS would provide the skin and Lute the tactile models, so between them they cover robot touch.
- We could pilot robots at Borusan logistics sites and in Borusan Otomotiv's parts handling.
- Later, Borusan Cat's mining and construction customers could serve as a tough testing ground.
VERDICT: Next steps for the company | green | Worth talking through spin-out terms and the first market
- Finish the spin-out and IP licence and close the pre-seed.
- Get evaluation kits to robot integrators.
- Prove durability and cost at volume.
- Choose a first vertical. Industrial pick-and-place looks like the obvious start.
## Exit
VERDICT: Comparables | gray | Few direct comps yet
- Money is flowing into touch-based robotics. Lute raised $20M within 10 months of founding.
- My exit case (est.) is about $300M ($150M to $600M) in 6 to 8 years, to a robotics or sensor company.
  - Our ~3.1% would be diluted to about 1.25% after three or four rounds.
  - That works out to about 15x MOIC (7.5x to 30x) and ~47% IRR (33% to 63%) over about seven years.
VERDICT: Timing | gray | 6 to 8 years, tied to dexterous robots
- Demand for touch grows as robots move out of cages and into shared, hands-on work.
- Hardware exits usually come after volume production is proven.
VERDICT: Possible acquirers | gray | A reasonable set of buyers
- Robot makers such as ABB, FANUC and Universal Robots
- Gripper makers like Schunk and OnRobot
- Humanoid and dexterous-robot companies
- Sensor companies such as TE Connectivity
- Long shot: a robot foundation-model company like Lute buying its hardware layer"""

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
            "notes": "Borusan Ventures invested in the seed (Oct 2025). Open question: Series B pro-rata.",
            "tags": TAG,
        },
        "source": "https://dealroom.co/news/160361-flai-lands-27m-series-a-as-ai-dealership-software-books-50-000-appointme/",
        "founders": [
            ("Ari Polakof", "CEO & co-founder", None, "Previously at HappyRobot (voice AI); founded Flai at Y Combinator"),
            ("Alen Polakof", "Co-founder", None, "Previously at HappyRobot (voice AI)"),
            ("Juan Alzugaray", "Co-founder", None, "Former Netflix data scientist"),
        ],
        "rounds": [
            ("Seed", "2025-10", 4_500_000, "First Round Capital (lead), Borusan Ventures, Y Combinator, Innovation "
             "Endeavors, Liquid 2 Ventures, SV Angel",
             "https://www.borusan.com/en/news/borusan-ventures-invests-in-flai-a-company-developing-ai-solutions-for-car-dealerships"),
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
        "questions": ["Would Flai localize a Turkish-language agent for a Borusan Otomotiv pilot?"],
        "competitors": [("Toma", "Voice AI for car dealerships (YC, a16z, $17M)",
                         "Flai has expanded into a full AI-native CRM")],
        "status": "Pitched", "next_action": "Propose a Borusan Otomotiv service-drive pilot before the Series B",
        "terms": {"check": 720_000, "post_money": 400_000_000, "round_size": 60_000_000, "dilution_pct": 25,
                  "years": 4, "exit_low": 800_000_000, "exit_base": 1_200_000_000, "exit_high": 2_000_000_000},
        "memo_title": "Flai (follow-on)", "memo": FLAI_MEMO,
        "sources": [("TechCrunch, seed", "https://techcrunch.com/2025/10/03/flai-is-the-latest-startup-bringing-ai-to-car-dealerships/"),
                    ("Borusan, investment note", "https://www.borusan.com/en/news/borusan-ventures-invests-in-flai-a-company-developing-ai-solutions-for-car-dealerships"),
                    ("Dealroom, Series A", "https://dealroom.co/news/160361-flai-lands-27m-series-a-as-ai-dealership-software-books-50-000-appointme/"),
                    ("Borusan Otomotiv", "https://www.borusan.com/en/group-companies/borusan-otomotiv-group")],
        "ic": [
            ("Why put more money in at a much higher price instead of keeping the seed stake?",
             "Skipping a second round would signal weak conviction and lose our seat; the follow-on is sized to hold "
             "~1.2% and is conditional on a Borusan Otomotiv pilot, which is where the strategic return comes from."),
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
            "notes": "Founder Josh Ross spoke at Borusan AI Studio Meetup'26 at Timo Kilp's invitation.",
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
        "questions": ["Would Ironloop run a paid design-partner pilot at one of our plants?"],
        "competitors": [("Nozomi Networks", "OT security; acquired by Mitsubishi Electric (~$1B, 2025)",
                         "Ironloop is on-prem and air-gap first, deployed in under an hour"),
                        ("Claroty", "OT and cyber-physical security platform", "Lighter, compliance-led entry point"),
                        ("Dragos", "OT threat detection and response", "Configuration drift and compliance focus")],
        "status": "Pitched", "next_action": "Ask Timo for an intro call with Josh Ross about a plant pilot",
        "terms": {"check": 500_000, "post_money": 30_000_000, "round_size": 6_000_000, "dilution_pct": 50,
                  "years": 6, "exit_low": 300_000_000, "exit_base": 600_000_000, "exit_high": 1_000_000_000},
        "memo_title": "Ironloop (seed)", "memo": IRONLOOP_MEMO,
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
            ("Which Borusan business uses it first?",
             "A Borusan Pipe mill in Gemlik or Houston: OT asset inventory and drift monitoring, then Borusan EnBW sites and the port."),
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
]

# ---------------------------------------------------------------------------------------------------------------


def _memo_document(ex: dict) -> str:
    sources = " · ".join(f"[{t}]({u})" for t, u in ex["sources"])
    body = templates.format_verdicts(ex["memo"])
    return "\n".join([
        f"# Investment memo: {ex['memo_title']}",
        "_Example memo for Borusan Ventures · public facts as of December 2026 · figures marked (est.) are "
        "assumptions_", "",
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
        cvc.save_lens(conn, cvc.BORUSAN_PRESET)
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
        conn, COLLECTION, "Flai, Ironloop and HAPTOS, each with a VC case-study memo, deal terms and IC questions")
    repo.add_to_collection(conn, cid, list(ids.values()))
    return ids


def loaded(conn) -> bool:
    return any(repo.find_duplicates(conn, ex["profile"]["name"], ex["profile"]["website"])["exact"] for ex in EXAMPLES)
