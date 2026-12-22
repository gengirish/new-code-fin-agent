/**
 * Captured side-by-side for the /compare/chatgpt page.
 *
 * Keep this null until a REAL capture exists: the page returns 404 while it is null.
 * Fill it only by following docs/COMPLIANCE_POSITIONING.md §3 (live-mode Quorum run plus an
 * unedited general-purpose LLM answer from the same day). Never put invented or "illustrative"
 * output here. Raw captures for this one: docs/compare-captures/aapl-2026-12-10/.
 */

export interface CapturedClaim {
  agent: string;
  stance: "bullish" | "bearish" | "neutral";
  text: string;
  /** Verbatim span from the source document. */
  evidenceSpan: string;
  sourceLabel: string;
  sourceUrl: string;
}

export interface ComparisonCapture {
  ticker: string;
  /** ISO date both runs were made. */
  capturedOn: string;
  quorum: {
    /** Must be "live": stub-mode output is never published. */
    mode: "live";
    rating: string;
    conviction: number;
    dissent: string;
    claims: CapturedClaim[];
    debate: { bull: string; bear: string };
    journalEntry: string;
  };
  chatgpt: {
    /** Short name for the other side, used in headings: "ChatGPT" or "OpenAI API". */
    product: string;
    /** Exact model id or the model name the app showed. */
    model: string;
    /** How the answer was obtained, shown under the heading. */
    via: string;
    prompt: string;
    /** Full unedited answer. */
    answer: string;
  };
}

export const CHATGPT_COMPARISON: ComparisonCapture | null = {
  ticker: "AAPL",
  capturedOn: "2026-12-10",
  quorum: {
    mode: "live",
    rating: "Hold",
    conviction: 0.65,
    dissent: "Bull case (not adopted): Apple's near-term upside remains intact despite regulatory headwinds. The company's foldable iPhone momentum is real and driving market growth, analyst positioning as a defensive \"super staple\" reflects genuine capital strength, and active debt management signals confidence in execution. While the EU fine appeal creates near-term noise, the technical structure remains above key moving averages and…\n\nBear case (not adopted): Apple's near-term upside remains constrained by unresolved regulatory overhang and deteriorating technical momentum, despite the bull case's emphasis on foldable iPhone traction and capital management. The €1.84 billion EU antitrust fine appeal—actively litigated as of December 9, 2026—creates material uncertainty that offsets near-term catalysts. More critically, Apple's AI strategy remains softw…\n\nRisk committee: Apple presents a balanced risk-reward profile with material offsetting forces. The bull case rests on solid fundamentals (foldable iPhone momentum, active capital management via $3.25B debt issuance, and defensive \"super staple\" positioning), while the bear case correctly identifies unresolved regulatory tail risk (€1.84B EU antitrust fine under active litigation as of December 9, 2026) and softwa…\n\nReviewer approved the draft decision unchanged. Reviewer notes: Approved unchanged by Claude Code (AI agent) for the /compare capture. Not a human investment committee review.",
    claims: [
      {
        agent: "bull_researcher",
        stance: "bullish",
        text: "Apple's foldable iPhone Duo is driving meaningful growth in the foldable smartphone market, with Wall Street optimism building around this new product category as a growth driver.",
        evidenceSpan: "CNBC’s MacKenzie Sigalos joins “Closing Bell” to report on Apple’s early dominance in the foldable smartphone market, growing optimism on Wall Street",
        sourceLabel: "CNBC, Dec 7, 2026",
        sourceUrl: "https://www.cnbc.com/video/2026/12/07/appleas-iphone-duo-is-single-handedly-driving-growth-in-the-foldable-phone-market.html",
      },
      {
        agent: "bull_researcher",
        stance: "bullish",
        text: "Analyst consensus has strengthened with Morgan Stanley reiterating Overweight and Evercore ISI branding Apple a 'super staple,' reflecting confidence in the company's defensive positioning and capital return strategy.",
        evidenceSpan: "Evercore ISI reiterated an Outperform rating and a $380 price target, with analyst Amit Daryanani describing the iPhone maker as a \"super staple\" and a rare safe haven in large-cap technology",
        sourceLabel: "GuruFocus via Yahoo Finance, Dec 8, 2026",
        sourceUrl: "https://finance.yahoo.com/markets/stocks/articles/apple-stocks-rise-1-04-181231735.html",
      },
      {
        agent: "bear_researcher",
        stance: "bearish",
        text: "Apple's AI strategy lacks concrete product definition—company is discussing App Store for AI agents and iOS reinvention rather than shipping differentiated AI hardware, creating execution risk and competitive vulnerability.",
        evidenceSpan: "Apple needs to rethink the iPhone’s software for the AI era, not replace the iPhone itself.",
        sourceLabel: "Bloomberg (Mark Gurman), Dec 6, 2026",
        sourceUrl: "https://www.bloomberg.com/news/newsletters/2026-12-06/apple-discusses-ai-agent-app-store-exploring-leather-like-techwoven-replacement",
      },
      {
        agent: "news_analyst",
        stance: "neutral",
        text: "Apple is contesting a €1.84 billion EU antitrust fine in Luxembourg court, representing one of the largest penalties Brussels has issued.",
        evidenceSpan: "The hearing in Luxembourg runs over two days, December 9 and 10, and the court has not set a date for its ruling",
        sourceLabel: "GuruFocus via Yahoo Finance, Dec 9, 2026",
        sourceUrl: "https://finance.yahoo.com/markets/stocks/articles/apple-stocks-edge-lower-eu-181736215.html",
      },
    ],
    debate: {
      bull: "Apple's near-term upside remains intact despite regulatory headwinds. The company's foldable iPhone momentum is real and driving market growth, analyst positioning as a defensive \"super staple\" reflects genuine capital strength, and active debt management signals confidence in execution. While the EU fine appeal creates near-term noise, the technical structure remains above key moving averages and the 7–10% December quarter guidance provides a concrete catalyst. The bear case overstates AI execution risk—Apple's iOS reinvention strategy is already underway and does not require hardware replacement to drive value.",
      bear: "Apple's near-term upside remains constrained by unresolved regulatory overhang and deteriorating technical momentum, despite the bull case's emphasis on foldable iPhone traction and capital management. The €1.84 billion EU antitrust fine appeal—actively litigated as of December 9, 2026—creates material uncertainty that offsets near-term catalysts. More critically, Apple's AI strategy remains software-centric and dependent on iOS reinvention rather than hardware differentiation, limiting the company's ability to justify premium valuation in a competitive AI-driven market. While foldable momentum is real, it is already priced into consensus \"super staple\" positioning and insufficient to overcome regulatory and execution headwinds.",
    },
    journalEntry: "Logged 2026-12-10 02:51 UTC in the decision journal: AAPL, Hold, conviction 65%, approved unchanged at the review checkpoint. No outcome scored yet; the journal scores it against outcomes once they are measured.",
  },
  chatgpt: {
    product: "OpenAI API",
    model: "gpt-5.5-2026-04-23",
    via: "OpenAI Chat Completions API, one user message, no system prompt, default settings. Captured 2026-12-10 02:50 UTC.",
    prompt: "Write an investment committee memo on AAPL: thesis, key risks, and a buy/hold/sell recommendation with conviction.",
    answer: "## Investment Committee Memo: Apple Inc. — AAPL\n\n**Recommendation:** **HOLD / Market Weight**  \n**Conviction:** **Medium-High — 7/10**  \n**Time Horizon:** 12–24 months  \n**Note:** This memo is based on information available through my June 2024 knowledge cutoff and does not incorporate live market prices or subsequent earnings releases.\n\n---\n\n# 1. Executive Summary\n\nApple remains one of the highest-quality businesses in global public equities: an iconic consumer brand, deeply embedded ecosystem, massive installed base, high-margin services segment, strong free cash flow generation, and aggressive share repurchases. The long-term franchise remains intact.\n\nHowever, the stock’s risk/reward is less compelling at elevated valuation levels, particularly given muted near-term revenue growth, iPhone maturity, China pressure, regulatory overhang, and uncertain timing of AI-related monetization. Apple’s business quality warrants a premium multiple, but the company needs either a clear AI-led device upgrade cycle, renewed hardware growth, or faster services expansion to justify meaningful upside from already-rich expectations.\n\n**Bottom line:** Own Apple, but do not aggressively add unless valuation becomes more attractive or evidence emerges that Apple Intelligence / on-device AI is driving a material upgrade cycle.\n\n---\n\n# 2. Core Investment Thesis\n\n## A. Apple’s ecosystem remains exceptionally durable\n\nApple’s core advantage is not simply hardware quality, but the **closed-loop ecosystem** spanning iPhone, Mac, iPad, Apple Watch, AirPods, App Store, iCloud, Apple Pay, AppleCare, Apple TV+, Apple Music, and emerging AI functionality.\n\nKey ecosystem strengths:\n\n- **High switching costs:** Customers accumulate apps, subscriptions, photos, messages, wearables, payments, and services within Apple’s ecosystem.\n- **Premium brand equity:** Apple commands pricing power that few hardware companies can match.\n- **Integrated hardware/software control:** This supports performance, privacy, security, and user experience differentiation.\n- **Large installed base:** Apple’s active installed base provides recurring monetization opportunities through services and replacement cycles.\n\nThe installed base is the foundation of Apple’s long-term cash flow durability.\n\n---\n\n## B. Services growth improves margin mix and earnings resilience\n\nApple’s Services segment is strategically important because it carries significantly higher gross margins than hardware. Services include App Store revenue, iCloud, Apple Music, Apple TV+, AppleCare, licensing, payments, and subscriptions.\n\nThe Services business:\n\n- Increases revenue visibility.\n- Raises overall gross margins.\n- Deepens customer lock-in.\n- Provides a recurring revenue layer on top of cyclical hardware sales.\n\nEven if iPhone unit growth remains modest, Services can support earnings growth over time through higher ARPU across Apple’s installed base.\n\nThat said, Services growth is no longer a hidden asset. The market already values Apple partly as a consumer platform company rather than a pure hardware manufacturer.\n\n---\n\n## C. Capital return remains a major component of shareholder value\n\nApple continues to generate enormous free cash flow and has historically returned substantial capital through buybacks and dividends.\n\nThe buyback is particularly important because Apple’s organic growth has slowed. Repurchases help drive EPS growth even when revenue growth is modest.\n\nApple’s balance sheet and cash generation give it flexibility to:\n\n- Repurchase shares.\n- Increase dividends.\n- Invest in AI, silicon, content, health, and other long-term opportunities.\n- Absorb cyclical downturns.\n\nHowever, buybacks are less value-accretive when conducted at elevated valuation multiples. Capital return remains a positive, but it is not enough on its own to create a strong buy case at any price.\n\n---\n\n## D. AI could create a new upgrade cycle, but monetization remains uncertain\n\nApple’s June 2024 announcement of **Apple Intelligence** signaled its approach to generative AI: privacy-focused, integrated into the operating system, and optimized for on-device processing where possible.\n\nPotential positives:\n\n- AI features may encourage iPhone upgrades, particularly if limited to newer devices.\n- Apple can differentiate through privacy and hardware/software integration.\n- AI may enhance Siri, productivity, messaging, photos, and app experiences.\n- On-device AI could increase the importance of Apple Silicon.\n\nHowever, the investment case should not yet assume a major AI revenue inflection. Key questions remain:\n\n- Will consumers upgrade specifically for AI features?\n- Will Apple monetize AI directly or primarily use it to protect ecosystem relevance?\n- Can Apple close the perceived innovation gap versus Microsoft, Google, OpenAI, and others?\n- Will AI features be compelling enough to lengthen Apple’s premium positioning?\n\nAI is a meaningful upside option, but not yet a proven growth driver.\n\n---\n\n# 3. Financial and Valuation View\n\nApple’s financial profile remains elite:\n\n- Very high free cash flow generation.\n- Strong gross margins, supported by Services.\n- High return on invested capital.\n- Large-scale buyback capacity.\n- Exceptional balance sheet flexibility.\n\nThe concern is not financial quality. The concern is **valuation versus growth**.\n\nApple’s revenue growth has been modest, with iPhone and other hardware categories showing maturity. At a premium earnings multiple, investors are paying not only for quality but also for a degree of future growth reacceleration.\n\nFor Apple to materially outperform from an already-premium valuation, the company likely needs at least one of the following:\n\n1. A strong AI-led iPhone upgrade cycle.  \n2. Sustained double-digit Services growth.  \n3. Stabilization or recovery in China.  \n4. New product category success.  \n5. Continued margin expansion.  \n6. A broader market willingness to pay even higher multiples for mega-cap quality.\n\nWithout these, Apple’s return profile may be more modest and more dependent on buybacks and multiple stability.\n\n---\n\n# 4. Key Risks\n\n## 1. Valuation risk\n\nApple is an outstanding company, but valuation matters. If the stock trades at a high multiple while revenue growth remains low-single-digit, multiple compression could offset EPS growth.\n\nThis is the central risk to recommending a Buy.\n\n---\n\n## 2. iPhone maturity\n\nThe iPhone remains Apple’s most important product economically and strategically. The global smartphone market is mature, replacement cycles have lengthened, and incremental innovation has become harder.\n\nIf AI does not shorten replacement cycles or increase ASPs, iPhone growth could remain subdued.\n\n---\n\n## 3. China exposure\n\nChina is both a major end market and a critical part of Apple’s supply chain. Risks include:\n\n- Local competition, especially Huawei.\n- Geopolitical tension.\n- Consumer nationalism.\n- Regulatory pressure.\n- Supply chain disruption.\n- Government restrictions on foreign technology.\n\nA prolonged China slowdown would pressure both revenue growth and investor sentiment.\n\n---\n\n## 4. Regulatory and antitrust pressure\n\nApple faces scrutiny globally around the App Store, payments, default settings, and platform control. Risks include:\n\n- Lower App Store commission rates.\n- Forced payment alternatives.\n- Greater app sideloading requirements.\n- Restrictions on default apps or ecosystem bundling.\n- Fines or behavioral remedies.\n\nRegulatory pressure could impair Services margins and weaken ecosystem control.\n\n---\n\n## 5. AI execution risk\n\nApple has historically excelled at productizing technology rather than being first. But in generative AI, platform relevance is strategically important.\n\nIf Apple’s AI features lag competitors or fail to excite consumers, the company could face perception risk and lose some premium positioning.\n\n---\n\n## 6. Product concentration\n\nDespite Services growth, Apple remains heavily dependent on iPhone economics. Newer categories such as wearables and Vision Pro are promising but not yet large enough to materially diversify the business away from iPhone.\n\n---\n\n# 5. Catalysts\n\nPotential upside catalysts include:\n\n- Strong iPhone upgrade cycle driven by Apple Intelligence.\n- Better-than-expected Services growth.\n- China stabilization.\n- Margin expansion.\n- Continued aggressive buybacks.\n- New AI features improving ecosystem stickiness.\n- Positive regulatory outcomes.\n- New product category traction, including Vision Pro or health-related devices.\n\nPotential downside catalysts include:\n\n- Weak iPhone demand.\n- China revenue deterioration.\n- Regulatory actions affecting App Store economics.\n- AI disappointment.\n- Multiple compression due to rising rates or slower growth.\n- Hardware margin pressure.\n\n---\n\n# 6. Recommendation\n\n## Recommendation: HOLD / Market Weight\n\nApple should remain a core holding for portfolios seeking exposure to high-quality large-cap technology franchises. The business is too strong to justify a Sell absent excessive valuation or clear deterioration in fundamentals.\n\nHowever, I would not recommend aggressive incremental buying at a premium valuation unless the committee has strong conviction that AI will drive a material replacement cycle.\n\n### Why not Buy?\n\nBecause the current investment case relies heavily on quality, buybacks, and potential AI upside rather than visible near-term growth acceleration. At elevated multiples, the margin of safety is limited.\n\n### Why not Sell?\n\nBecause Apple’s ecosystem, brand, installed base, free cash flow, and capital return make it one of the most resilient businesses in the market. Selling outright risks exiting a compounder with significant optionality.\n\n---\n\n# 7. What Would Change the Recommendation?\n\n## Upgrade to Buy if:\n\n- Valuation becomes materially more attractive.\n- Apple Intelligence drives clear evidence of faster iPhone upgrades.\n- Services growth accelerates sustainably.\n- China stabilizes.\n- Regulatory risk becomes less severe.\n- Apple demonstrates credible AI monetization.\n\n## Downgrade to Sell if:\n\n- The stock rerates to extreme valuation levels without earnings growth support.\n- iPhone demand deteriorates structurally.\n- Services margins face severe regulatory pressure.\n- China weakness becomes persistent and material.\n- Apple falls meaningfully behind in AI-driven user experience.\n\n---\n\n# Final View\n\nApple remains a world-class franchise, but the stock appears more like a **high-quality hold** than a compelling new-money buy. The long-term business remains strong, and AI offers upside optionality, but muted hardware growth and premium valuation limit the near-term risk/reward.\n\n**Final recommendation: HOLD / Market Weight**  \n**Conviction: 7/10**",
  },
};
