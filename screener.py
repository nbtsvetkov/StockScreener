import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime


def safe_numeric(value):
    try:
        if pd.isna(value) or value is None:
            return None
        return float(value)
    except:
        return None


def calculate_dcf_intrinsic_value(stock, info, scenario='realistic'):
    """
    Calculate DCF with 3 scenarios:
    - optimistic: High growth, low discount rate
    - realistic: Moderate growth, market discount rate
    - pessimistic: Low growth, high discount rate
    """
    try:
        cashflow = stock.cashflow
        if cashflow.empty:
            return None

        ocf = safe_numeric(cashflow.loc['Operating Cash Flow', cashflow.columns[
            0]] if 'Operating Cash Flow' in cashflow.index else None)
        capex = safe_numeric(
            cashflow.loc['Capital Expenditure', cashflow.columns[0]] if 'Capital Expenditure' in cashflow.index else 0)

        if ocf is None or ocf <= 0:
            return None

        fcf = ocf + capex
        if fcf <= 0:
            return None

        shares = safe_numeric(info.get('sharesOutstanding'))
        market_cap = safe_numeric(info.get('marketCap'))
        current_price = safe_numeric(info.get('currentPrice'))
        sector = info.get('sector', '')

        if shares and market_cap and current_price and current_price > 0:
            calculated_shares = market_cap / current_price
            if abs(shares - calculated_shares) / max(calculated_shares, 1) > 0.5:
                shares = calculated_shares

        if not shares or shares == 0:
            return None

        fcf_per_share = fcf / shares

        if abs(fcf_per_share) > 500 or abs(fcf_per_share) < 0.01:
            return None

        # SCENARIO-BASED PARAMETERS
        if scenario == 'optimistic':
            if sector in ['Technology', 'Communication Services']:
                high_growth, med_growth, terminal_growth = 0.18, 0.12, 0.05
            elif sector in ['Healthcare', 'Consumer Cyclical']:
                high_growth, med_growth, terminal_growth = 0.15, 0.10, 0.04
            elif sector in ['Financial Services']:
                high_growth, med_growth, terminal_growth = 0.12, 0.08, 0.03
            else:
                high_growth, med_growth, terminal_growth = 0.10, 0.06, 0.03
            discount_rate = 0.08

        elif scenario == 'pessimistic':
            if sector in ['Technology', 'Communication Services']:
                high_growth, med_growth, terminal_growth = 0.08, 0.05, 0.02
            elif sector in ['Healthcare', 'Consumer Cyclical']:
                high_growth, med_growth, terminal_growth = 0.06, 0.04, 0.02
            elif sector in ['Financial Services']:
                high_growth, med_growth, terminal_growth = 0.05, 0.03, 0.02
            else:
                high_growth, med_growth, terminal_growth = 0.04, 0.02, 0.015
            discount_rate = 0.12

        else:  # realistic
            if sector in ['Technology', 'Communication Services']:
                high_growth, med_growth, terminal_growth = 0.12, 0.08, 0.03
            elif sector in ['Healthcare', 'Consumer Cyclical']:
                high_growth, med_growth, terminal_growth = 0.10, 0.06, 0.025
            elif sector in ['Financial Services']:
                high_growth, med_growth, terminal_growth = 0.08, 0.05, 0.025
            else:
                high_growth, med_growth, terminal_growth = 0.06, 0.04, 0.02
            discount_rate = 0.10

        # DCF Calculation
        pv_fcf = sum([fcf_per_share * (1 + high_growth) ** year / (1 + discount_rate) ** year for year in range(1, 6)])
        pv_fcf += sum(
            [fcf_per_share * (1 + high_growth) ** 5 * (1 + med_growth) ** (year - 5) / (1 + discount_rate) ** year for
             year in range(6, 11)])

        fcf_year_10 = fcf_per_share * (1 + high_growth) ** 5 * (1 + med_growth) ** 5
        terminal_value = (fcf_year_10 * (1 + terminal_growth)) / (discount_rate - terminal_growth)
        pv_terminal = terminal_value / (1 + discount_rate) ** 10

        intrinsic_value = pv_fcf + pv_terminal

        # Sanity Check 1: Extreme deviation
        if current_price and (intrinsic_value > current_price * 5 or intrinsic_value < current_price * 0.1):
            return None

        # Sanity Check 2: Too close to price (only for realistic scenario)
        if scenario == 'realistic' and current_price and abs(intrinsic_value - current_price) / current_price < 0.01:
            print(f"⚠️ {scenario.upper()} DCF={intrinsic_value:.2f} suspiciously close to price={current_price:.2f}")

            values = []

            # Method 1: Forward P/E
            fwd_pe = safe_numeric(info.get('forwardPE'))
            fwd_eps = safe_numeric(info.get('forwardEps'))

            if fwd_pe and fwd_eps and fwd_pe > 0 and fwd_eps > 0:
                fwd_value = fwd_pe * fwd_eps

                if abs(fwd_value - current_price) / current_price > 0.05:
                    values.append(fwd_value)
                    print(f"  Forward P/E: ${fwd_value:.2f}")

            # Method 2: PEG Fair Value
            peg = safe_numeric(info.get('pegRatio'))
            eps = safe_numeric(info.get('trailingEps'))
            growth = safe_numeric(info.get('earningsGrowth'))

            if peg and eps and growth and peg > 0 and eps > 0 and growth > 0:
                capped_growth = min(growth, 0.50)
                fair_pe = peg * (capped_growth * 100)
                peg_value = eps * fair_pe

                if peg_value > 0 and peg_value < current_price * 3:
                    values.append(peg_value)

            # Method 3: Trailing P/E adjusted
            trailing_pe = safe_numeric(info.get('trailingPE'))
            trailing_eps = safe_numeric(info.get('trailingEps'))

            if trailing_pe and trailing_eps and growth and trailing_pe > 0 and trailing_eps > 0 and growth > 0:
                capped_growth = min(growth, 0.30)
                adjusted_pe = trailing_pe * (1 + capped_growth)
                trailing_value = trailing_eps * adjusted_pe

                if trailing_value > 0 and trailing_value < current_price * 2:
                    values.append(trailing_value)

            if values:
                avg_value = sum(values) / len(values)
                print(f"✅ Multi-method average: ${avg_value:.2f}")
                return avg_value

            return None

        return intrinsic_value if intrinsic_value > 0 else None

    except Exception as e:
        print(f"DCF error ({scenario}): {e}")
        return None


def get_with_fallback(stock, info, key, fallback_funcs):
    value = safe_numeric(info.get(key))
    if value is not None:
        return value
    for fallback in fallback_funcs:
        try:
            value = fallback(stock)
            if value is not None:
                return value
        except:
            continue
    return 0.0


def fallback_roe(stock):
    try:
        balance = stock.balance_sheet
        income = stock.income_stmt
        if not balance.empty and not income.empty:
            net_income = income.loc['Net Income', balance.columns[0]]
            equity = balance.loc['Stockholders Equity', balance.columns[0]]
            return float(net_income / equity) if equity != 0 else None
    except:
        return None


def fallback_operating_margin(stock):
    try:
        income = stock.income_stmt
        if not income.empty:
            op_income = income.loc['Operating Income', income.columns[0]]
            revenue = income.loc['Total Revenue', income.columns[0]]
            return float(op_income / revenue) if revenue != 0 else None
    except:
        return None


def fallback_net_margin(stock):
    try:
        income = stock.income_stmt
        if not income.empty:
            net_income = income.loc['Net Income', income.columns[0]]
            revenue = income.loc['Total Revenue', income.columns[0]]
            return float(net_income / revenue) if revenue != 0 else None
    except:
        return None


def fallback_debt_to_equity(stock):
    try:
        balance = stock.balance_sheet
        if not balance.empty:
            debt = balance.loc['Total Debt', balance.columns[0]]
            equity = balance.loc['Stockholders Equity', balance.columns[0]]
            return float(debt / equity) if equity != 0 else None
    except:
        return None


def fallback_current_ratio(stock):
    try:
        balance = stock.balance_sheet
        if not balance.empty:
            current_assets = balance.loc['Current Assets', balance.columns[0]]
            current_liab = balance.loc['Current Liabilities', balance.columns[0]]
            return float(current_assets / current_liab) if current_liab != 0 else None
    except:
        return None


def calculate_roic(stock):
    try:
        balance = stock.balance_sheet
        income = stock.income_stmt
        if balance.empty or income.empty:
            return None
        op_income = income.loc['Operating Income', income.columns[0]] if 'Operating Income' in income.index else None
        pretax = income.loc['Pretax Income', income.columns[0]] if 'Pretax Income' in income.index else None
        tax = income.loc['Tax Provision', income.columns[0]] if 'Tax Provision' in income.index else None
        tax_rate = 0.25
        if pretax and tax and pretax != 0:
            tax_rate = tax / pretax
        nopat = op_income * (1 - tax_rate) if op_income else None
        equity = balance.loc[
            'Stockholders Equity', balance.columns[0]] if 'Stockholders Equity' in balance.index else None
        debt = balance.loc['Total Debt', balance.columns[0]] if 'Total Debt' in balance.index else 0
        cash = balance.loc['Cash Cash Equivalents And Short Term Investments', balance.columns[
            0]] if 'Cash Cash Equivalents And Short Term Investments' in balance.index else 0
        net_debt = max(0, debt - cash)
        invested_capital = equity + net_debt if equity else None
        roic = (nopat / invested_capital) if nopat and invested_capital and invested_capital != 0 else None
        return roic
    except:
        return None


def calculate_fcf_margin(stock):
    try:
        income = stock.income_stmt
        cashflow = stock.cashflow
        if income.empty or cashflow.empty:
            return None
        revenue = income.loc['Total Revenue', income.columns[0]] if 'Total Revenue' in income.index else None
        ocf = cashflow.loc[
            'Operating Cash Flow', cashflow.columns[0]] if 'Operating Cash Flow' in cashflow.index else None
        capex = cashflow.loc[
            'Capital Expenditure', cashflow.columns[0]] if 'Capital Expenditure' in cashflow.index else 0
        if not revenue or not ocf:
            return None
        fcf = ocf + capex
        fcf_margin = fcf / revenue if revenue != 0 else None
        return fcf_margin
    except:
        return None


def determine_scenario_assumptions(intrinsic_opt, intrinsic_real, intrinsic_pess, current_price):
    """Generate human-readable scenario descriptions"""
    scenarios = {
        'optimistic': f"High growth sustained, discount rate 8%",
        'realistic': f"Moderate growth, market rate 10%",
        'pessimistic': f"Economic slowdown, discount rate 12%"
    }
    return scenarios


def diagnose_failures(row):
    reasons = []
    buy_triggers = []
    tier1_fails = []

    if row['Market_Cap'] <= 1000000000:
        tier1_fails.append("Market Cap <$1B")
    if row['ROE'] <= 0.15:
        tier1_fails.append(f"ROE {row['ROE'] * 100:.1f}% <15%")
    if row['Operating_Margin'] <= 0.15:
        tier1_fails.append(f"Op Margin {row['Operating_Margin'] * 100:.1f}% <15%")
    if row['Net_Margin'] <= 0.10:
        tier1_fails.append(f"Net Margin {row['Net_Margin'] * 100:.1f}% <10%")
    if row['Debt_to_Equity'] >= 1.0:
        tier1_fails.append(f"Debt/Equity {row['Debt_to_Equity']:.2f} >=1.0")

    tier2_fails = []
    if not row['Tier1_OK']:
        tier2_fails.append("Failed Tier1")
    elif row['P_E_TTM'] > 0:
        pe_threshold = 35 if row['Sector'] in ['Technology', 'Healthcare', 'Consumer Cyclical',
                                               'Communication Services'] else 20
        if row['P_E_TTM'] >= pe_threshold:
            tier2_fails.append(f"P/E {row['P_E_TTM']:.1f} >={pe_threshold}")
    if row['ROIC'] <= 0.12:
        tier2_fails.append(f"ROIC {row['ROIC'] * 100:.1f}% <12%")

    # Use REALISTIC scenario for MOS checks
    if row['MOS_Realistic_percent'] < -20:
        reasons.append(f"OVERVALUED {abs(row['MOS_Realistic_percent']):.0f}%")
        intrinsic = row['Intrinsic_Realistic']
        buy_triggers.append(f"Price drops to ${intrinsic * 0.9:.2f}")
    elif row['MOS_Realistic_percent'] < 0:
        reasons.append(f"Overvalued {abs(row['MOS_Realistic_percent']):.0f}%")
        buy_triggers.append(f"Price <${row['Intrinsic_Realistic']:.2f}")

    if tier1_fails:
        reasons.append(f"Tier1: {'; '.join(tier1_fails)}")
        if 'ROE' in ' '.join(tier1_fails):
            buy_triggers.append("ROE >15%")
        if 'Margin' in ' '.join(tier1_fails):
            buy_triggers.append("Improve margins")
        if 'Debt' in ' '.join(tier1_fails):
            buy_triggers.append("Reduce debt")

    if tier2_fails and row['Tier1_OK']:
        reasons.append(f"Tier2: {'; '.join(tier2_fails)}")

    if not reasons:
        reasons.append("Low quality")
    if not buy_triggers:
        buy_triggers.append("Improve fundamentals")

    return ' | '.join(reasons), ' OR '.join(buy_triggers)


def screen_stocks(tickers, custom_settings=None):
    """Main screening function with 3-scenario analysis"""

    settings = {
        'min_market_cap': 1000000000,
        'min_roe': 0.15,
        'min_op_margin': 0.15,
        'min_net_margin': 0.10,
        'max_debt_equity': 1.0,
        'min_roic': 0.12,
        'tech_pe_threshold': 35,
        'other_pe_threshold': 20,
        'mos_buy': 20,
        'mos_strong_buy': 30
    }

    if custom_settings:
        settings.update(custom_settings)

    print(f"Screening {len(tickers)} tickers...")
    results = []

    for ticker in tickers:
        print(f"Processing {ticker}...")
        try:
            stock = yf.Ticker(ticker)
            info = stock.info

            roe = get_with_fallback(stock, info, 'returnOnEquity', [fallback_roe])
            op_margin = get_with_fallback(stock, info, 'operatingMargins', [fallback_operating_margin])
            net_margin = get_with_fallback(stock, info, 'profitMargins', [fallback_net_margin])
            debt_eq = get_with_fallback(stock, info, 'debtToEquity', [fallback_debt_to_equity])
            if debt_eq and debt_eq > 5:
                debt_eq = debt_eq / 100
            current_ratio = get_with_fallback(stock, info, 'currentRatio', [fallback_current_ratio])

            roic = calculate_roic(stock) or (roe * 0.85 if roe else 0)
            fcf_margin = calculate_fcf_margin(stock) or (op_margin * 0.65 if op_margin else 0)

            # CALCULATE 3 SCENARIOS
            intrinsic_opt = calculate_dcf_intrinsic_value(stock, info, 'optimistic')
            intrinsic_real = calculate_dcf_intrinsic_value(stock, info, 'realistic')
            intrinsic_pess = calculate_dcf_intrinsic_value(stock, info, 'pessimistic')

            current_price = safe_numeric(info.get('currentPrice')) or 0

            row = {
                'Ticker': ticker,
                'Name': info.get('longName', 'N/A'),
                'Sector': info.get('sector', 'N/A'),
                'Industry': info.get('industry', 'N/A'),
                'Market_Cap': safe_numeric(info.get('marketCap')) or 0,
                'Current_Price': current_price,

                # SCENARIO VALUATIONS
                'Intrinsic_Optimistic': intrinsic_opt if intrinsic_opt else 0,
                'Intrinsic_Realistic': intrinsic_real if intrinsic_real else 0,
                'Intrinsic_Pessimistic': intrinsic_pess if intrinsic_pess else 0,

                # FUNDAMENTALS
                'P_E_TTM': safe_numeric(info.get('trailingPE')) or 0,
                'Forward_PE': safe_numeric(info.get('forwardPE')) or 0,
                'PEG_Ratio': safe_numeric(info.get('pegRatio')) or 0,
                'PB_Ratio': safe_numeric(info.get('priceToBook')) or 0,
                'EV_EBITDA': safe_numeric(info.get('enterpriseToEbitda')) or 0,
                'ROE': roe or 0,
                'ROA': safe_numeric(info.get('returnOnAssets')) or 0,
                'ROIC': roic or 0,
                'Operating_Margin': op_margin or 0,
                'Net_Margin': net_margin or 0,
                'FCF_Margin': fcf_margin or 0,
                'Debt_to_Equity': debt_eq or 0,
                'Current_Ratio': current_ratio or 0,
                'Revenue_Growth_YoY': (safe_numeric(info.get('revenueGrowth')) or 0) * 100,
                'Earnings_Growth_YoY': (safe_numeric(info.get('earningsGrowth')) or 0) * 100,
                'Dividend_Yield': safe_numeric(info.get('dividendYield')) or 0,
                'Insider_Ownership': (safe_numeric(info.get('heldPercentInsiders')) or 0) * 100,
                'Institutional_Ownership': (safe_numeric(info.get('heldPercentInstitutions')) or 0) * 100,
                'Short_Interest': (safe_numeric(info.get('shortPercentOfFloat')) or 0) * 100,
                'Beta': safe_numeric(info.get('beta')) or 0,
            }

            results.append(row)
            print(f"{ticker} ✓")

        except Exception as e:
            print(f"{ticker} ✗ Error: {e}")
            continue

    if not results:
        return pd.DataFrame()

    df = pd.DataFrame(results)

    # CALCULATE MOS FOR ALL 3 SCENARIOS
    df['MOS_Optimistic_percent'] = (
                (df['Intrinsic_Optimistic'] - df['Current_Price']) / df['Intrinsic_Optimistic'] * 100).fillna(0)
    df['MOS_Realistic_percent'] = (
                (df['Intrinsic_Realistic'] - df['Current_Price']) / df['Intrinsic_Realistic'] * 100).fillna(0)
    df['MOS_Pessimistic_percent'] = (
                (df['Intrinsic_Pessimistic'] - df['Current_Price']) / df['Intrinsic_Pessimistic'] * 100).fillna(0)

    # SCENARIO DESCRIPTIONS
    df['Scenario_Optimistic'] = "High growth (15-18%), discount 8%"
    df['Scenario_Realistic'] = "Moderate growth (8-12%), discount 10%"
    df['Scenario_Pessimistic'] = "Low growth (4-8%), discount 12%"

    # TIER 1
    df['Tier1_OK'] = (
            (df['Market_Cap'] > settings['min_market_cap']) &
            (df['ROE'] > settings['min_roe']) &
            (df['Operating_Margin'] > settings['min_op_margin']) &
            (df['Net_Margin'] > settings['min_net_margin']) &
            (df['Debt_to_Equity'] < settings['max_debt_equity'])
    )

    # TIER 2
    tech_sectors = ['Technology', 'Healthcare', 'Consumer Cyclical', 'Communication Services']
    df['PE_threshold'] = np.where(df['Sector'].isin(tech_sectors),
                                  settings['tech_pe_threshold'],
                                  settings['other_pe_threshold'])
    df['Tier2_OK'] = df['Tier1_OK'] & (df['P_E_TTM'] > 0) & (df['P_E_TTM'] < df['PE_threshold']) & (
            df['ROIC'] > settings['min_roic'])

    # TIER 3 Score (based on REALISTIC scenario)
    df['Tier3_Score'] = 0
    df.loc[df['ROE'] > 0.30, 'Tier3_Score'] += 2
    df.loc[df['Operating_Margin'] > 0.25, 'Tier3_Score'] += 2
    df.loc[df['ROIC'] > 0.20, 'Tier3_Score'] += 1
    df.loc[(df['Dividend_Yield'] > 0.02) & (df['Dividend_Yield'] < 0.05), 'Tier3_Score'] += 1
    df.loc[df['Insider_Ownership'] > 10, 'Tier3_Score'] += 1
    df.loc[df['Short_Interest'] < 5, 'Tier3_Score'] += 1

    # MOS BONUS (realistic scenario)
    df.loc[df['MOS_Realistic_percent'] > settings['mos_strong_buy'], 'Tier3_Score'] += 3
    df.loc[(df['MOS_Realistic_percent'] > settings['mos_buy']) & (
            df['MOS_Realistic_percent'] <= settings['mos_strong_buy']), 'Tier3_Score'] += 2
    df.loc[(df['MOS_Realistic_percent'] > 10) & (df['MOS_Realistic_percent'] <= settings['mos_buy']), 'Tier3_Score'] += 1

    # MOS PENALTY
    df.loc[df['MOS_Realistic_percent'] < -20, 'Tier3_Score'] -= 3
    df.loc[(df['MOS_Realistic_percent'] >= -20) & (df['MOS_Realistic_percent'] < -10), 'Tier3_Score'] -= 2
    df.loc[(df['MOS_Realistic_percent'] >= -10) & (df['MOS_Realistic_percent'] < 0), 'Tier3_Score'] -= 1
    df['Tier3_Score'] = df['Tier3_Score'].clip(0, 10)

    df['Final_Rating'] = np.where(df['Tier2_OK'], df['Tier3_Score'],
                                  np.where(df['Tier1_OK'], df['Tier3_Score'] * 0.5, 0))

    # RECOMMENDATIONS (based on realistic scenario)
    df['Recommendation'] = 'AVOID'
    df.loc[(df['Final_Rating'] >= 7) & (
            df['MOS_Realistic_percent'] > settings['mos_strong_buy']), 'Recommendation'] = 'STRONG BUY'
    df.loc[(df['Final_Rating'] >= 5) & (df['MOS_Realistic_percent'] > settings['mos_buy']), 'Recommendation'] = 'BUY'
    df.loc[(df['Final_Rating'] >= 5) & (df['MOS_Realistic_percent'] < 0), 'Recommendation'] = 'WATCHLIST'
    df.loc[
        (df['Final_Rating'] < 5) & (df['MOS_Realistic_percent'] > settings['mos_buy']), 'Recommendation'] = 'OPPORTUNISTIC'

    # Diagnostics
    avoid_reasons = []
    buy_triggers = []
    for idx, row in df.iterrows():
        reason, trigger = diagnose_failures(row)
        avoid_reasons.append(reason)
        buy_triggers.append(trigger)

    df['Avoid_Reason'] = avoid_reasons
    df['Buy_Trigger'] = buy_triggers

    print(f"Screening complete: {len(df)} stocks analyzed")
    return df.sort_values('Final_Rating', ascending=False)
