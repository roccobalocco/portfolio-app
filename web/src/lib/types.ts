// Answers of the API used by the pages (requests are checked by the server).
export type N = number | null;
export interface Asset {
  id: number; isin: string; name: string; symbol: string; proxy_symbol: string; asset_class: string; area: string; region: string; instrument: string; currency: string;
  price_source: string; price_mult: N; manual_price: N; accrued: N; notes: string; replication: string; ter: N; tax_rate: N; coupon: string; coupon_freq: number;
}
/** Money columns shared by a position and by the total. */
type Money = Record<'value' | 'cost' | 'pnl' | 'pnl_pct' | 'day_change' | 'day_change_pct' | 'accrued' | 'tax' | 'net' | 'ter_cost' | 'realized' | 'income', number>;
export type Totals = Money & Record<'n_positions' | 'stamp' | 'ter_missing', number>;
export type Position = Asset & Money & {qty: number; avg_price: number; last: number; weight: number; quote_time: N};
export interface Share { label: string; value: number; weight: number }
export interface Portfolio { positions: Position[]; totals: Totals; allocation: Record<'asset_class' | 'area' | 'region' | 'instrument', Share[]>; updated: string; demo: boolean; late?: string[] }
export interface Transaction { id: number; asset_id: number; asset_name: string; date: string; kind: string; quantity: number; price: number; fees: number; note: string; source: string | null }

export interface Settings { opening_date: string | null; strategies: Strategy[]; pages: Page[]; demo: boolean; welcome: boolean }
export interface Me { email: string | null; role: string; quota: {used: number; limit: number} | null; tickets?: number }
export interface User { email: string; role: string; status: string; daily: N; used: number; limit: number; at_limit: boolean; last_seen: string | null }
export interface Ticket { isin: string; status: 'open' | 'manual' | 'done'; symbol?: string | null; new?: boolean; tries?: number; created: string; last_try?: string | null }

export interface Payment { asset_id: number; key: string; date: string; name: string; kind: string; gross: number; net: number }
export interface Due { items: Payment[]; skipped: number }
export interface Income { events: {date: string; name: string; kind: string; gross: number; net: number}[]; missing: {id: number; name: string}[]; gross: number; net: number }
export interface BuyPlan { orders: {name: string; symbol: string; qty: number; price: number; amount: number; after: number; target: number}[]; left: number; empty: string[]; full: N }

export interface ExposureAsset {
  id: number; name: string; symbol: string; value: number; bond: boolean; method: string; source: string; date: string | null; count: number;
  countries: Record<string, number>; sectors: Record<string, number>; operations: Record<string, number> | null; reported: N;
}
export interface Exposure { assets: ExposureAsset[]; countries: Record<string, {name: string; region: string; area: string}> }
export type Holding = [name: string, isin: string, country: string, sector: string, value: number, funds: string[]];
/** Pairs and groups hold positions in `labels` and `names`. */
export interface Overlap { labels: string[]; names: string[]; matrix: number[][]; pairs: {a: number; b: number; share: number; top: string[]}[]; same: number[][] }

export interface Component { chain: string[]; weight: number; label?: string }
export interface Owned extends Component { label: string; asset_id: number; symbol: string; class: string }
/** proxies: ETFs compared in place of the regions the user does not own. */
export interface Strategy { name: string; targets: Record<string, number>; proxies?: Record<string, string[]> }
export interface Benchmark { id: string; name: string; components: Component[] }

export interface Performance {
  empty?: false; start: string; end: string; first_date: string;
  kpi: Record<'start_value' | 'end_value' | 'flows' | 'gain' | 'twr' | 'annualized' | 'irr' | 'irr_period' | 'max_drawdown', N>;
  series: {dates: string[]; value: N[]; invested: N[]; twr: N[]; drawdown: N[]};
  benchmark: {symbol: string; values: N[]} | null;
  per_asset: {id: number; name: string; symbol: string | null; start_value: N; end_value: N; flows: N; gain: N; return: N; contribution: N}[];
  monthly: {month: string; return: N; value: N; flows: N; gain: N}[];
  yearly: {year: number; return: N; value: N; flows: N; gain: N}[];
}

export type Metric = 'total' | 'cagr' | 'final' | 'invested' | 'irr' | 'vol' | 'sharpe' | 'sortino' | 'max_dd' | 'underwater' | 'ulcer' | 'upi' | 'calmar' | 'best_month' | 'worst_month' | 'pos_months' | 'best_year' | 'worst_year' | 'rebalances' | 'beta' | 'corr' | 'tracking_error' | 'excess_cagr' | 'info_ratio';
export type DateMetric = 'dd_peak' | 'dd_trough' | 'dd_recovery';
export interface Failed { error: string }
/** Every start of a holding time: `growth` has one value a month. */
export interface Rolling {
  cagr: N[]; n: number; min: N; p10: N; median: N; p90: N; max: N; worst_start: string; loss: N; swr_min: N; swr_median: N; beats?: N;
  growth: Record<'mean' | 'p10' | 'median' | 'p90', N[]>;
}
export interface BacktestResult {
  name: string; vs: string | null; metrics: Partial<Record<Metric, N> & Record<DateMetric, string | null>>;
  index: N[]; wealth: N[]; drawdown: N[]; rolling: Record<string, Rolling>; yearly: {year: number; return: number}[]; scenarios: {name: string; from: string; to: string; return: N}[];
}
export interface Proxy { asset: string; proxy: string; from: string; to: string; similarity: N }
/** Substitutes used (the least similar first) and refused, and the instrument whose prices start last. */
export interface History { proxies: Proxy[]; refused: Pick<Proxy, 'asset' | 'proxy' | 'similarity'>[]; limit: {date: string; label: string}; own_only: boolean }
/** The lines share `dates`; every rolling line starts at the beginning of `rolling_dates`. */
export interface Backtest extends History { error?: undefined; dates: string[]; rolling_dates: string[]; start: string; end: string; results: BacktestResult[]; warnings: string[]; repairs: Record<string, number> }
/** What the analysis page keeps: the answer plus the amounts it was asked with. */
export type Report = Backtest & {money: {initial: number; monthly: number; inflation: number}};
export interface Correlation { error?: string; labels: string[]; matrix: N[][]; months: number; weight: number[]; risk: number[]; from: string; to: string }

export interface LabRow { label: string; chain: string[]; w: number; cur: number | null }
export interface FrontierPoint { vol: number; ret: number }
export interface FrontierPortfolio extends FrontierPoint { name: string; weights: Record<string, number>; gap?: N; similar?: boolean; within_limits?: boolean }
type Weighted = FrontierPoint & {weights: Record<string, number>; range?: Record<string, [number, number]>};
export interface FrontierResult {
  frontier: Weighted[]; resampled: Weighted[]; band: {vol: number; lo: number; hi: number}[]; portfolios: FrontierPortfolio[]; assets: (FrontierPoint & {label: string})[];
  references: Record<'min_variance' | 'max_sharpe' | 'equal_weight', Weighted | null>; history: {from: string; to: string; months: number}; method: {rf: number}; proxies: Proxy[]; refused: History['refused']; own_only: boolean; limit: string; warnings: string[];
}
type P = '5' | '10' | '25' | '50' | '75' | '90' | '95';
export interface MonteCarlo extends History {
  error?: undefined; months: number; n: number; method: string; history_months: number; history_from: string; hist_cagr: N; hist_vol: N;
  bands: Record<P, N[]>; invested: number[]; final: Record<P, N>; prob_loss: N; prob_double: N; worst_path_dd: N;
  histogram: {counts: number[]; edges: number[]}; inflation: number;
}

export type Cell = string | number | null | {eur: number};
export interface Chart { label: string; y0?: number; xtitle: string; log?: boolean; tick?: string; hover: string; band?: {lo: number[]; hi: number[]; names: [string, string]; color: number}; lines: {y: number[]; name: string; color: number; dash?: string; wide?: boolean}[] }
export interface PageCard { id: string; title: string; wide?: boolean; more?: boolean; exp?: boolean; help?: string[]; text?: string[]; list?: string[]; pick?: string; first?: number; charts?: Chart[]; note?: string; links?: {url: string; label: string}[]; table?: {pin?: boolean; head: string[]; left?: number[]; rows: Cell[][]; mark?: number} }
export interface Page { id: string; title: string; heading?: string; cards: PageCard[] }

/** One file read by the import: `cols` says which column holds each field. */
export interface FileTable { name: string; names: string[]; sample: string[][]; kind: 'orders' | 'positions'; head: number; fields: Record<string, string>; cols: Record<string, number>; error: string | null }
export interface ImportResult {
  preview: boolean; files: FileTable[]; positions: number;
  orders: {state: 'new' | 'dup' | 'skip' | 'unmatched'; when: string | null; name: string; kind: string | null; qty: number; price: N; fees: number; why?: string}[];
  derived: {name: string; date: string; source: string; kind: string; qty: number; price: number; final_qty: number}[];
  actions: {name: string; isin: string; action: string; symbol?: string}[];
}
