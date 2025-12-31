from flask import Flask, render_template, request, jsonify
import screener
import json
from datetime import datetime
import os
import requests
import numpy as np
import hashlib

app = Flask(__name__)
app.secret_key = 'buffett_screener_secret_key_2025'

HISTORY_FILE = 'search_history.json'
RESULTS_FOLDER = 'saved_results'
PORTFOLIO_FILE = 'portfolio.json'

if not os.path.exists(RESULTS_FOLDER):
    os.makedirs(RESULTS_FOLDER)


def load_history():
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'r') as f:
            return json.load(f)
    return []


def save_to_history(tickers, results):
    history_list = load_history()
    timestamp = datetime.now()
    search_id = hashlib.md5(f"{timestamp.isoformat()}{','.join(tickers)}".encode()).hexdigest()[:12]
    results_file = f"{RESULTS_FOLDER}/{search_id}.json"

    with open(results_file, 'w') as f:
        json.dump(results, f, indent=2)

    entry = {
        'id': search_id,
        'timestamp': timestamp.strftime('%Y-%m-%d %H:%M:%S'),
        'tickers': tickers,
        'count': len(results),
        'top_pick': results[0]['Ticker'] if results else 'N/A',
        'top_recommendation': results[0]['Recommendation'] if results else 'N/A',
        'results_file': results_file
    }

    history_list.insert(0, entry)
    history_list = history_list[:50]

    with open(HISTORY_FILE, 'w') as f:
        json.dump(history_list, f, indent=2)

    return search_id


def resolve_ticker(input_str):
    input_clean = input_str.strip()
    if len(input_clean) <= 5 and input_clean.replace('-', '').replace('.', '').isalpha():
        return input_clean.upper()

    try:
        print(f"🔍 Searching Yahoo Finance for: '{input_clean}'")
        url = "https://query2.finance.yahoo.com/v1/finance/search"
        params = {
            'q': input_clean,
            'quotesCount': 1,
            'newsCount': 0,
            'enableFuzzyQuery': False,
            'quotesQueryId': 'tss_match_phrase_query'
        }
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(url, params=params, headers=headers, timeout=5)

        if response.status_code == 200:
            data = response.json()
            if 'quotes' in data and len(data['quotes']) > 0:
                first_match = data['quotes'][0]
                ticker = first_match.get('symbol', '').upper()
                name = first_match.get('longname', first_match.get('shortname', ''))
                print(f"✅ Found: {ticker} - {name}")
                return ticker

        print(f"⚠️ No results from Yahoo API")

    except Exception as e:
        print(f"❌ Search error: {e}")

    print(f"🔄 Using input as-is: {input_clean.upper()}")
    return input_clean.upper()


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/settings')
def settings():
    return render_template('settings.html')


@app.route('/history')
def history():
    hist = load_history()
    return render_template('history.html', history=hist)


@app.route('/screen', methods=['POST'])
def screen():
    try:
        data = request.get_json()
        tickers_raw = data.get('tickers', '')
        tickers_input = [t.strip() for t in tickers_raw.split(',') if t.strip()]
        tickers = [resolve_ticker(t) for t in tickers_input]

        print(f"📊 Resolved: {dict(zip(tickers_input, tickers))}")

        screen_settings = data.get('settings', {})

        if not tickers:
            return jsonify({'error': 'No tickers provided'}), 400

        df = screener.screen_stocks(tickers, screen_settings)

        if df.empty:
            return jsonify({'error': 'No results found'}), 400

        results = df.replace({np.nan: 0, np.inf: 0, -np.inf: 0}).to_dict('records')
        search_id = save_to_history(tickers, results)

        print(f"✅ Saved search with ID: {search_id}")

        return jsonify({'results': results})

    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/details/<ticker>')
def details(ticker):
    try:
        df = screener.screen_stocks([ticker.upper()])
        if df.empty:
            return "Stock not found", 404

        stock_data = df.iloc[0].to_dict()
        return render_template('details.html', stock=stock_data)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Error: {str(e)}", 500


@app.route('/saved/<search_id>')
def load_saved_results(search_id):
    try:
        results_file = f"{RESULTS_FOLDER}/{search_id}.json"

        if not os.path.exists(results_file):
            return "Results not found. This search may have been deleted.", 404

        with open(results_file, 'r') as f:
            results = json.load(f)

        history_list = load_history()
        timestamp = "Unknown"
        for item in history_list:
            if item.get('id') == search_id:
                timestamp = item.get('timestamp')
                break

        return render_template('saved_results.html', results=results, search_id=search_id, timestamp=timestamp)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Error loading results: {str(e)}", 500


# ============== PORTFOLIO ==============

def load_portfolio():
    """Зарежда portfolio от JSON файл"""
    if os.path.exists(PORTFOLIO_FILE):
        try:
            with open(PORTFOLIO_FILE, 'r') as f:
                data = json.load(f)

            if isinstance(data, list):
                print("🔄 Converting portfolio from list to dict...")
                portfolio_dict = {}
                for item in data:
                    if isinstance(item, dict) and 'ticker' in item:
                        ticker = item['ticker']
                        portfolio_dict[ticker] = item

                with open(PORTFOLIO_FILE, 'w') as f_out:
                    json.dump(portfolio_dict, f_out, indent=2)

                print(f"✅ Converted {len(portfolio_dict)} items to dict format")
                return portfolio_dict

            elif isinstance(data, dict):
                return data

            else:
                print(f"⚠️ portfolio.json contains {type(data)}, expected dict")
                return {}

        except Exception as e:
            print(f"❌ Error loading portfolio: {e}")
            import traceback
            traceback.print_exc()
            return {}
    return {}


def save_portfolio(portfolio_dict):
    """Записва portfolio в JSON файл"""
    with open(PORTFOLIO_FILE, 'w') as f:
        json.dump(portfolio_dict, f, indent=2)
    print(f"💾 Saved portfolio with {len(portfolio_dict)} items")


def get_asset_price(ticker, asset_type):
    """Взима текущата цена на актив"""
    try:
        import yfinance as yf

        if asset_type == 'CASH':
            return 1.0

        stock = yf.Ticker(ticker)
        info = stock.info

        price = (info.get('currentPrice') or
                 info.get('regularMarketPrice') or
                 info.get('previousClose') or
                 0)

        print(f"💰 {ticker} ({asset_type}): ${price}")
        return float(price) if price else 0

    except Exception as e:
        print(f"❌ Error getting price for {ticker}: {e}")
        return 0


def get_exchange_rates():
    """Връща dict с exchange rates към USD"""
    try:
        import yfinance as yf

        rates = {'USD': 1.0}

        # EUR
        try:
            eur = yf.Ticker("EURUSD=X")
            rates['EUR'] = eur.info.get('regularMarketPrice', 1.05)
        except Exception as e:
            print(f"⚠️ Error fetching EUR rate: {e}")
            rates['EUR'] = 1.05

        # GBP
        try:
            gbp = yf.Ticker("GBPUSD=X")
            rates['GBP'] = gbp.info.get('regularMarketPrice', 1.27)
        except Exception as e:
            print(f"⚠️ Error fetching GBP rate: {e}")
            rates['GBP'] = 1.27

        # BGN (via EUR)
        rates['BGN'] = rates['EUR'] / 1.95583

        print(f"💱 Exchange rates: {rates}")
        return rates

    except Exception as e:
        print(f"⚠️ Exchange rate error: {e}")
        return {'USD': 1.0, 'EUR': 1.05, 'GBP': 1.27, 'BGN': 0.51}


def get_exchange_rate(currency):
    """Взима exchange rate към USD"""
    rates = get_exchange_rates()
    return rates.get(currency, 1.0)


def convert_gold_to_usd(amount, unit, price_input, currency, is_total_price=False):
    """Конвертира злато в USD"""
    if is_total_price:
        price_per_unit = price_input / amount
        print(f"🔧 Total price: {price_input} {currency} / {amount} {unit} = {price_per_unit:.2f} {currency}/unit")
    else:
        price_per_unit = price_input
        print(f"🔧 Price per unit: {price_per_unit} {currency}/{unit}")

    if currency != 'USD':
        exchange_rate = get_exchange_rate(currency)
    else:
        exchange_rate = 1.0

    price_usd_per_unit = price_per_unit * exchange_rate
    print(f"💵 {price_per_unit:.2f} {currency}/{unit} = ${price_usd_per_unit:.2f}/{unit}")

    if unit == 'GRAMS':
        amount_in_oz = amount / 31.1035
        price_per_oz = price_usd_per_unit * 31.1035
    elif unit == 'KG':
        amount_in_oz = amount * 32.1507
        price_per_oz = price_usd_per_unit / 32.1507
    else:  # TROY_OZ
        amount_in_oz = amount
        price_per_oz = price_usd_per_unit

    print(f"✅ {amount_in_oz:.4f} oz @ ${price_per_oz:.2f}/oz = ${amount_in_oz * price_per_oz:.2f} total")

    return amount_in_oz, price_per_oz


@app.route('/portfolio')
def portfolio():
    return render_template('portfolio.html')


@app.route('/portfolio/summary')
def portfolio_summary():
    """Връща summary на портфолиото с детайли за всеки asset"""
    try:
        portfolio_data = load_portfolio()

        total_value = 0.0
        asset_details = []

        for ticker, data in portfolio_data.items():
            shares = data.get('shares', 0)
            avg_price = data.get('avg_price', 0)
            asset_type = data.get('asset_type', 'STOCK')

            if data.get('price_locked'):
                current_price = avg_price
            elif data.get('manual_current_price') is not None:
                current_price = data.get('manual_current_price')
            elif data.get('current_price') is not None:
                current_price = data.get('current_price')
            else:
                current_price = avg_price

            value = shares * current_price
            total_value += value

            asset_details.append({
                'ticker': ticker,
                'asset_type': asset_type,
                'shares': shares,
                'avg_price': avg_price,
                'current_price': current_price,
                'value': value,
                'has_manual_price': data.get('manual_current_price') is not None,
                'price_locked': data.get('price_locked', False)
            })

        asset_details.sort(key=lambda x: x['value'], reverse=True)

        return jsonify({
            'success': True,
            'total': total_value,
            'count': len(asset_details),
            'details': asset_details
        })

    except Exception as e:
        print(f"❌ Error in portfolio_summary: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'success': False,
            'error': str(e),
            'total': 0,
            'count': 0,
            'details': []
        }), 500


@app.route('/portfolio/add', methods=['POST'])
def add_to_portfolio():
    try:
        data = request.get_json()
        print(f"📥 Received: {data}")

        ticker_input = data.get('ticker', '').strip()
        asset_type = data.get('asset_type', 'STOCK').upper()

        # ✅ НЕ конвертирай веднага - може да са празни!
        shares_input = data.get('shares')
        avg_price_input = data.get('avg_price')
        is_total_amount = data.get('is_total_amount', False)

        print(f"📊 Type: {asset_type}, shares={shares_input}, price={avg_price_input}, is_total={is_total_amount}")

        manual_current_price_per_oz = None

        # ========== SMART LOGIC ЗА STOCK/ETF/CRYPTO/INDEX ==========
        if asset_type in ['STOCK', 'ETF', 'CRYPTO', 'INDEX']:

            ticker = resolve_ticker(ticker_input)

            if asset_type == 'CRYPTO' and not ticker.endswith('-USD'):
                ticker = ticker + '-USD'
                print(f"🪙 Crypto ticker adjusted: {ticker}")

            # 1. Вземи текуща пазарна цена
            try:
                current_market_price = get_asset_price(ticker, asset_type)

                if current_market_price <= 0:
                    return jsonify({'error': f'Cannot fetch price for {ticker}'}), 400

                print(f"💰 Market price: ${current_market_price:.2f}")

            except Exception as e:
                return jsonify({'error': f'Price fetch error: {str(e)}'}), 400

            # 2. Изчисли shares и avg_price според сценария

            # Сценарий X: Amount: 5000, Price: 100
            if shares_input and avg_price_input:
                if is_total_amount:
                    # Amount е общо платени пари → изчисли shares
                    total_spent = float(shares_input)
                    price_per_share = float(avg_price_input)
                    shares = total_spent / price_per_share
                    avg_price = price_per_share
                    print(f"💵 Total ${total_spent:.2f} / ${price_per_share:.2f} = {shares:.4f} shares")
                else:
                    # Amount е брой акции
                    shares = float(shares_input)
                    avg_price = float(avg_price_input)
                    print(f"📊 {shares} shares @ ${avg_price:.2f}")

            # Сценарий Y: Amount: 5000, Price: празно → 5000 shares @ текуща цена
            elif shares_input and not avg_price_input:
                shares = float(shares_input)
                avg_price = current_market_price
                print(f"📊 {shares} shares @ market ${avg_price:.2f}")

            # Сценарий Z: Amount: празно, Price: 2000 → изчисли shares
            elif not shares_input and avg_price_input:
                total_spent = float(avg_price_input)
                shares = total_spent / current_market_price
                avg_price = current_market_price
                print(f"💸 ${total_spent:.2f} / ${current_market_price:.2f} = {shares:.4f} shares @ ${avg_price:.2f}")

            else:
                return jsonify({'error': 'Enter Amount or Price (or both)'}), 400

        # ========== GOLD LOGIC ==========
        elif asset_type == 'GOLD':
            ticker = 'GOLD-PHYSICAL'

            shares = float(data.get('shares', 0))
            avg_price = float(data.get('avg_price', 0))

            gold_unit = data.get('gold_unit', 'TROY_OZ')
            gold_currency = data.get('gold_currency', 'USD')
            is_total = data.get('is_total_price', False)

            if avg_price > 0:
                shares_in_oz, price_per_oz = convert_gold_to_usd(
                    shares,
                    gold_unit,
                    avg_price,
                    gold_currency,
                    is_total_price=is_total
                )

                shares = shares_in_oz
                avg_price = price_per_oz
            else:
                current_gold_price = get_asset_price('GC=F', 'GOLD')

                if gold_unit == 'GRAMS':
                    shares = shares / 31.1035
                elif gold_unit == 'KG':
                    shares = shares * 32.1507

                avg_price = current_gold_price

            # Ръчна текуща стойност
            manual_current_total = data.get('manual_current_price', None)
            current_currency = data.get('current_currency', gold_currency)

            if manual_current_total and float(manual_current_total) > 0:
                total_value_in_currency = float(manual_current_total)

                if current_currency != 'USD':
                    exchange_rate = get_exchange_rate(current_currency)
                    total_value_usd = total_value_in_currency * exchange_rate
                    print(
                        f"📌 Manual current: {total_value_in_currency} {current_currency} = ${total_value_usd:.2f} USD")
                else:
                    total_value_usd = total_value_in_currency
                    print(f"📌 Manual current: ${total_value_usd:.2f} USD")

                manual_current_price_per_oz = total_value_usd / shares
                print(f"📌 Manual price per oz: ${manual_current_price_per_oz:.2f}/oz")

        # ========== CASH LOGIC ==========
        elif asset_type == 'CASH':
            cash_currency = data.get('gold_currency', 'USD')
            ticker = f'CASH-{cash_currency}'
            cash_amount = float(data.get('shares', 0))

            if cash_currency != 'USD':
                exchange_rate = get_exchange_rate(cash_currency)
                value_in_usd = cash_amount * exchange_rate
                print(f"💵 Cash: {cash_amount} {cash_currency} = ${value_in_usd:.2f} USD")
            else:
                value_in_usd = cash_amount

            shares = 1.0
            avg_price = value_in_usd
            print(f"💰 Storing as: 1 unit @ ${avg_price:.2f}")

        # ========== OTHER LOGIC ==========
        elif asset_type == 'OTHER':
            ticker = ticker_input.upper() or 'ASSET'
            shares = float(data.get('shares', 1))
            avg_price = float(data.get('avg_price', 0))

            purchase_currency = data.get('gold_currency', 'USD')

            if avg_price > 0 and purchase_currency != 'USD':
                exchange_rate = get_exchange_rate(purchase_currency)
                avg_price_usd = avg_price * exchange_rate
                print(f"💵 Purchase: {avg_price} {purchase_currency} = ${avg_price_usd:.2f} USD")
                avg_price = avg_price_usd

            # Ръчна текуща стойност
            manual_current_total = data.get('manual_current_price', None)
            current_currency = data.get('current_currency', purchase_currency)

            if manual_current_total and float(manual_current_total) > 0:
                total_value_in_currency = float(manual_current_total)

                if current_currency != 'USD':
                    exchange_rate = get_exchange_rate(current_currency)
                    total_value_usd = total_value_in_currency * exchange_rate
                    print(
                        f"📌 Manual current: {total_value_in_currency} {current_currency} = ${total_value_usd:.2f} USD")
                else:
                    total_value_usd = total_value_in_currency
                    print(f"📌 Manual current: ${total_value_usd:.2f} USD")

                manual_current_price_per_oz = total_value_usd
                print(f"📌 Manual asset value: ${manual_current_price_per_oz:.2f}")

        else:
            return jsonify({'error': 'Unknown asset type'}), 400

        # ========== VALIDATION ==========
        if not ticker or shares <= 0:
            return jsonify({'error': 'Invalid ticker or amount'}), 400

        print(f"✅ Final: {ticker} | {shares:.4f} @ ${avg_price:.2f}")

        # ========== MERGE/CREATE LOGIC ==========
        portfolio_data = load_portfolio()
        merge_with_existing = data.get('merge_existing', True)

        if ticker in portfolio_data and merge_with_existing:
            # MERGE
            existing = portfolio_data[ticker]
            old_shares = existing['shares']
            old_avg = existing['avg_price']

            print(f"📊 MERGE: Existing {old_shares} @ ${old_avg:.2f} + New {shares} @ ${avg_price:.2f}")

            if asset_type == 'CASH':
                new_total_usd = (old_shares * old_avg) + (shares * avg_price)
                existing['shares'] = 1.0
                existing['avg_price'] = new_total_usd
                print(f"💵 CASH merged: New total ${new_total_usd:.2f}")
            else:
                new_total_shares = old_shares + shares
                new_weighted_avg = ((old_shares * old_avg) + (shares * avg_price)) / new_total_shares

                existing['shares'] = new_total_shares
                existing['avg_price'] = new_weighted_avg

                print(f"✅ MERGED: Total {new_total_shares:.4f} @ ${new_weighted_avg:.2f}")

            if manual_current_price_per_oz is not None:
                existing['manual_current_price'] = manual_current_price_per_oz

            existing['updated_date'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

            print(f"✏️ Updated {ticker}")

        else:
            # CREATE NEW
            if asset_type == 'OTHER' and ticker in portfolio_data:
                counter = 2
                while f"{ticker}-{counter}" in portfolio_data:
                    counter += 1
                ticker = f"{ticker}-{counter}"
                print(f"🆕 Creating new OTHER asset: {ticker}")

            new_entry = {
                'ticker': ticker,
                'asset_type': asset_type,
                'shares': shares,
                'avg_price': avg_price,
                'added_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }

            if manual_current_price_per_oz is not None:
                new_entry['manual_current_price'] = manual_current_price_per_oz

            if data.get('lock_price', False):
                new_entry['price_locked'] = True

            portfolio_data[ticker] = new_entry
            print(f"➕ Added {asset_type} {ticker}: {shares:.4f} @ ${avg_price:.2f}")

        save_portfolio(portfolio_data)

        return jsonify({'success': True})

    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/portfolio/delete/<ticker>', methods=['DELETE'])
def delete_from_portfolio(ticker):
    try:
        portfolio_data = load_portfolio()
        if ticker.upper() in portfolio_data:
            del portfolio_data[ticker.upper()]
            save_portfolio(portfolio_data)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/portfolio/sell', methods=['POST'])
def sell_asset():
    """Продава актив и добавя паричната стойност в Cash"""
    try:
        data = request.get_json()
        ticker = data.get('ticker')
        sell_amount = float(data.get('sell_amount'))
        sell_price = float(data.get('sell_price'))
        currency = data.get('currency', 'USD')
        cash_account = data.get('cash_account', 'CASH-USD')

        portfolio_data = load_portfolio()

        if ticker not in portfolio_data:
            return jsonify({'error': 'Asset not found'}), 404

        asset = portfolio_data[ticker]
        current_amount = asset['shares']

        if sell_amount > current_amount:
            return jsonify({'error': 'Cannot sell more than you own'}), 400

        total_received = sell_amount * sell_price

        if currency != 'USD':
            exchange_rates = get_exchange_rates()
            total_received_usd = total_received * exchange_rates.get(currency, 1.0)
        else:
            total_received_usd = total_received

        avg_cost = asset['avg_price']
        cost_basis = sell_amount * avg_cost
        profit_loss = total_received_usd - cost_basis
        profit_loss_pct = (profit_loss / cost_basis * 100) if cost_basis > 0 else 0

        print(f"💰 SELL {sell_amount} {ticker} @ ${sell_price} = ${total_received_usd:.2f}")
        print(f"📊 Cost basis: ${cost_basis:.2f}, P/L: ${profit_loss:.2f} ({profit_loss_pct:+.1f}%)")

        if sell_amount >= current_amount:
            del portfolio_data[ticker]
            print(f"🗑️ Sold entire position of {ticker}")
        else:
            asset['shares'] = current_amount - sell_amount
            asset['updated_date'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            print(f"📉 Reduced {ticker} to {asset['shares']:.4f}")

        if cash_account not in portfolio_data:
            portfolio_data[cash_account] = {
                'ticker': cash_account,
                'asset_type': 'CASH',
                'shares': 1.0,
                'avg_price': total_received_usd,
                'added_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            }
            print(f"➕ Created new cash account {cash_account} with ${total_received_usd:.2f}")
        else:
            cash_asset = portfolio_data[cash_account]
            old_cash = cash_asset['avg_price']
            new_cash = old_cash + total_received_usd
            cash_asset['avg_price'] = new_cash
            cash_asset['updated_date'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            print(f"💵 Added ${total_received_usd:.2f} to {cash_account} (new total: ${new_cash:.2f})")

        save_portfolio(portfolio_data)

        return jsonify({
            'success': True,
            'sold_amount': sell_amount,
            'received_usd': total_received_usd,
            'profit_loss': profit_loss,
            'profit_loss_pct': profit_loss_pct
        })

    except Exception as e:
        print(f"ERROR in sell: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/portfolio/refresh', methods=['POST'])
def refresh_portfolio():
    """Обновява цените на всички активи"""
    try:
        portfolio_data = load_portfolio()
        updated_count = 0

        for ticker, item in portfolio_data.items():
            if item.get('price_locked', False):
                print(f"🔒 Skipping {ticker} (price locked)")
                continue

            asset_type = item.get('asset_type', 'STOCK')

            try:
                if asset_type == 'CASH':
                    continue
                elif asset_type == 'GOLD':
                    new_price = get_asset_price('GC=F', 'GOLD')
                    if new_price > 0:
                        item['current_price'] = new_price
                        if 'manual_current_price' in item:
                            del item['manual_current_price']
                        print(f"🔄 Updated GOLD: ${new_price:.2f}/oz")
                        updated_count += 1
                elif asset_type == 'OTHER':
                    continue
                else:
                    import yfinance as yf
                    ticker_to_fetch = ticker

                    if asset_type == 'CRYPTO' and not ticker_to_fetch.endswith('-USD'):
                        ticker_to_fetch = ticker_to_fetch + '-USD'

                    stock = yf.Ticker(ticker_to_fetch)
                    new_price = stock.info.get('currentPrice') or stock.info.get('regularMarketPrice', 0)

                    if new_price > 0:
                        item['current_price'] = new_price
                        if 'manual_current_price' in item:
                            del item['manual_current_price']
                        print(f"🔄 Updated {ticker}: ${new_price:.2f}")
                        updated_count += 1

            except Exception as e:
                print(f"⚠️ Could not update {ticker}: {e}")

        save_portfolio(portfolio_data)
        print(f"✅ Refresh complete: {updated_count} assets updated")

        return jsonify({'success': True, 'updated': updated_count})

    except Exception as e:
        print(f"ERROR in refresh: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


@app.route('/portfolio/edit/<ticker>', methods=['GET'])
def get_portfolio_item(ticker):
    """Връща данните за един актив за редакция"""
    try:
        portfolio_data = load_portfolio()

        if ticker not in portfolio_data:
            return jsonify({'error': 'Asset not found'}), 404

        item = portfolio_data[ticker]
        return jsonify({
            'success': True,
            'data': item
        })

    except Exception as e:
        print(f"ERROR: {str(e)}")
        return jsonify({'error': str(e)}), 500


@app.route('/portfolio/update/<ticker>', methods=['PUT'])
def update_portfolio_item(ticker):
    """Обновява съществуваща позиция"""
    try:
        data = request.get_json()
        print(f"📝 Updating {ticker}: {data}")

        portfolio_data = load_portfolio()

        if ticker not in portfolio_data:
            return jsonify({'error': 'Asset not found'}), 404

        item = portfolio_data[ticker]

        if 'shares' in data:
            item['shares'] = float(data['shares'])

        if 'avg_price' in data:
            item['avg_price'] = float(data['avg_price'])

        if 'asset_type' in data:
            item['asset_type'] = data['asset_type']

        if 'manual_current_price' in data:
            if data['manual_current_price'] and float(data['manual_current_price']) > 0:
                item['manual_current_price'] = float(data['manual_current_price'])
            else:
                if 'manual_current_price' in item:
                    del item['manual_current_price']

        if 'price_locked' in data:
            item['price_locked'] = data['price_locked']
        else:
            item['price_locked'] = False

        item['updated_date'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        save_portfolio(portfolio_data)

        print(f"✅ Updated {ticker}")
        return jsonify({'success': True})

    except Exception as e:
        print(f"ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5001, debug=True)
