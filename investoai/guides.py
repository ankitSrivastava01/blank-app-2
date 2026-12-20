"""Original educational examples. Each entry supplies its own source and exercise."""

RATIOS = ("Zerodha Varsity · Profitability ratios",
          "https://zerodha.com/varsity/chapter/financial-ratio-analysis/")
GUIDES = {
    "stock-screening": (
        "How to read a stock screen",
        "Follow a recovery match from its first appearance in the rankings to a check against company filings.",
        ("NSE · Corporate financial results", "https://www.nseindia.com/companies-listing/corporate-filings-financial-results"),
        """<p>Start with a question you can test. Suppose you want to find businesses where the share price has recently recovered while reported sales are growing. Those two observations run on different clocks. The price changes each trading session. Sales change in the screen when results become available.</p>
        <h2>Rebuild one match</h2>
        <p>Imagine a share closed at ₹120 a year ago, ₹110 six months ago, ₹80 a month ago, ₹88 a week ago and ₹89 yesterday. Today it closes at ₹90. The one-year return is −25%, yet the monthly return is +12.5%. Both short periods are positive too. This passes the five recovery tests. A price of ₹89 today would fail the daily test because a flat day does not count as a gain.</p>
        <h2>Check the evidence behind the score</h2>
        <p>Open the company’s exchange filing. Match the quarter, year and whether the results are consolidated. Compare the sales figure with the same quarter a year earlier. If profit rose while sales barely changed, look for one-off income, a tax credit or lower borrowing costs. Each suggests a different reason for the change.</p>
        <aside>Record the date, exchange and one reason the screen could be misleading. A split can distort an unadjusted return. Two listings of one company can make your shortlist look more diverse than it is.</aside>"""),
    "roe": (
        "ROE and the shrinking equity base",
        "Calculate return on equity using two balance sheets and test whether a smaller denominator explains an improvement.",
        RATIOS,
        """<p>Return on equity (ROE) relates a period’s earnings to the accounting equity held by shareholders. A useful first question is how much profit the business generated for each ₹100 of average equity.</p>
        <h2>Use the opening and closing balances</h2>
        <p>Suppose ordinary shareholders’ equity starts at ₹80 crore and ends at ₹120 crore. Average equity is ₹100 crore. If annual profit attributable to those shareholders is ₹15 crore, ROE is 15%. Using only the closing balance gives 12.5%. Write down the convention before comparing figures from two websites.</p>
        <h2>Why ROE can rise with flat earnings</h2>
        <p>In a second example, annual profit stays at ₹15 crore while average equity falls to ₹75 crore following a buyback. ROE becomes 20%. No extra rupee of profit was needed. If the buyback was funded by borrowing, the interest bill may rise next year.</p>
        <aside>Try a three-year table with profit, average equity, debt and interest expense. Mark the year of any share issue or buyback. When equity is close to zero or negative, a percentage can be hard to interpret. Read the balance sheet first.</aside>"""),
    "roce": (
        "ROCE and the cost of expansion",
        "Work through operating profit and capital employed before judging a business that has just opened a new plant.",
        RATIOS,
        """<p>Return on capital employed (ROCE) compares operating earnings with capital tied up in a business. For this exercise use earnings before interest and tax (EBIT) divided by average capital employed. Define capital employed as total assets less current liabilities. Other definitions exist, so apply one consistently.</p>
        <h2>Follow a factory through its first year</h2>
        <p>A manufacturer starts with ₹200 crore of capital employed and finishes with ₹300 crore. Average capital is ₹250 crore. EBIT of ₹30 crore produces 12% ROCE. Last year the same EBIT on ₹200 crore earned 15%.</p>
        <p>Suppose the new plant opened in November. Capital was committed during construction, while sales from the plant contributed for only a few months. A falling ratio alone cannot tell you whether orders are weak or capacity has barely begun to operate.</p>
        <h2>Read the next set of results</h2>
        <p>If average capital settles at ₹300 crore, EBIT would have to reach ₹45 crore to return to 15%. Look for capacity use, margins and inventory changes in the annual report. A rise in unsold stock can absorb capital even as the factory produces more units.</p>
        <aside>Compare businesses with similar capital needs. A bank’s funding model makes this manufacturing example a poor template for analysing its accounts.</aside>"""),
    "pe-ratio": (
        "What is inside a P/E ratio?",
        "Separate changes in share price from changes in earnings and see how a one-time gain affects a valuation multiple.",
        ("Zerodha Varsity · Valuation ratios", "https://zerodha.com/varsity/chapter/financial-ratios-part-3/"),
        """<p>The price-to-earnings ratio divides the share price by earnings per share (EPS). At ₹240 with trailing twelve-month EPS of ₹12, the multiple is 20. That tells you how much the market price represents per rupee of past earnings. It cannot tell you when you will earn your money back.</p>
        <h2>A bargain on paper</h2>
        <p>Suppose EPS jumps to ₹20 while the price stays at ₹240. P/E falls to 12. The income statement shows that ₹8 per share came from selling a warehouse. Excluding this hypothetical after-tax gain leaves ₹12 of earnings per share and the old 20 multiple. Treat that adjustment as a scenario and keep the reported figure alongside it.</p>
        <h2>Make a fair comparison</h2>
        <p>Use the same time period for both companies. A forward P/E uses forecasts, while a trailing multiple uses reported results. Check whether EPS is diluted and whether both prices and share counts reflect a recent split. A negative EPS does not yield a useful cheapness ranking.</p>
        <aside>Try keeping the price fixed and cutting EPS by a quarter. At ₹9 of EPS the multiple rises to about 26.7. How sensitive is your comparison to a single strong quarter dropping out of the trailing year?</aside>"""),
    "diversification": (
        "Diversification beyond the number of stocks",
        "Map overlapping holdings to the same business risks and calculate the impact of a sector decline.",
        ("Investor.gov · Asset allocation and diversification", "https://www.investor.gov/introduction-investing/getting-started/asset-allocation"),
        """<p>Counting rows in a watchlist can overstate diversification. A company listed on both NSE and BSE still earns its revenue from the same business. Holding it through a fund can add a third route to the same exposure.</p>
        <h2>Look through the fund</h2>
        <p>Imagine a ₹1 lakh portfolio with ₹30,000 in bank shares, ₹40,000 in a fund and ₹30,000 in other holdings. The fund factsheet shows 25% in banks. That adds ₹10,000 to direct bank exposure. Assuming the remaining holdings have none, banks account for 40% of the portfolio.</p>
        <p>If every bank position fell 20% while everything else stayed flat, the portfolio would lose ₹8,000, or 8%. This simplified exercise isolates one risk. During real market stress, sectors can move together.</p>
        <h2>Build a second map</h2>
        <p>Group holdings by a shared pressure such as rising fuel costs, borrowing rates or reliance on one export market. Companies in different industry categories can still respond to the same shock.</p>
        <aside>Write down the date of each fund factsheet and the weight of each overlapping holding. Update the map when holdings change. Diversification may reduce concentration risk but cannot prevent all losses.</aside>"""),
    "investment-risk": (
        "Investment risk when you need the money",
        "Explore drawdowns, inflation and liquidity with a worked example of a payment due during a market decline.",
        ("Investor.gov · Introduction to investing", "https://www.investor.gov/introduction-investing"),
        """<p>Two investors can hold identical shares and face different risks. One has a fee payment in six months. The other has no planned withdrawal for years. A temporary fall can become a permanent shortfall for the first investor.</p>
        <h2>The arithmetic of a loss</h2>
        <p>A ₹1 lakh holding falls by 30% to ₹70,000. It now needs a gain of ₹30,000 divided by ₹70,000, about 42.9%, to recover. If ₹20,000 is withdrawn at the low point, only ₹50,000 remains invested. Even a subsequent 42.9% recovery brings the remaining balance to roughly ₹71,450.</p>
        <h2>Consider what the quote leaves out</h2>
        <p>A closing price records a past trade. A large sell order in a thinly traded share could execute at lower prices. Fees, taxes and the time needed to access proceeds can further change what is available on a payment date.</p>
        <p>Purchasing power also matters. With a hypothetical 6% gain and 5% inflation over one year, the real return before tax is 1.06 divided by 1.05 minus one, about 0.95%.</p>
        <aside>List each planned withdrawal and its deadline. For each, ask what happens if prices fall, trading is interrupted or inflation exceeds your assumption. A single average return cannot answer these questions.</aside>"""),
}
