-- The demo's company database: what ten US companies reported to the SEC, from its public XBRL "company facts".
-- Postgres runs this once, when the demo-db container first starts.
-- The comments are what StateSync reads to learn what the tables mean.

CREATE SCHEMA sec;
SET search_path = sec;

CREATE TABLE companies (
  cik     integer PRIMARY KEY,
  ticker  text NOT NULL UNIQUE,
  name    text NOT NULL
);
COMMENT ON TABLE companies IS 'The ten companies.';
COMMENT ON COLUMN companies.cik IS 'The number the SEC knows the company by.';

CREATE TABLE facts (
  cik           integer NOT NULL REFERENCES companies,
  tag           text NOT NULL,
  unit          text NOT NULL,
  period_start  date,
  period_end    date NOT NULL,
  value         numeric NOT NULL,
  form          text NOT NULL,
  filed         date NOT NULL,
  accession     text NOT NULL
);
COMMENT ON TABLE facts IS 'Every figure as it appears in each annual report (10-K). The same figure is there once per report that repeats it, and quarterly figures are mixed in. For yearly figures use annual_metrics.';
COMMENT ON COLUMN facts.tag IS 'The name of the figure in US accounting rules (us-gaap), such as NetIncomeLoss. metric_tags gives the everyday name.';
COMMENT ON COLUMN facts.period_start IS 'Empty for a figure at one moment, such as total assets.';
COMMENT ON COLUMN facts.filed IS 'The day the report was filed.';
COMMENT ON COLUMN facts.accession IS 'The SEC''s number for the report.';

CREATE TABLE metric_tags (
  metric    text NOT NULL,
  tag       text NOT NULL,
  priority  integer NOT NULL,
  PRIMARY KEY (metric, tag)
);
COMMENT ON TABLE metric_tags IS 'Which accounting tags stand for which everyday metric. Companies use different tags for the same thing, and change them over the years.';
COMMENT ON COLUMN metric_tags.priority IS 'If a company reports several of them, the lowest number counts.';

INSERT INTO metric_tags VALUES
  ('revenue', 'Revenues', 1),
  ('revenue', 'RevenueFromContractWithCustomerExcludingAssessedTax', 2),
  ('revenue', 'SalesRevenueNet', 3),
  ('revenue', 'SalesRevenueGoodsNet', 4),
  ('cost_of_revenue', 'CostOfRevenue', 1),
  ('cost_of_revenue', 'CostOfGoodsAndServicesSold', 2),
  ('gross_profit', 'GrossProfit', 1),
  ('operating_income', 'OperatingIncomeLoss', 1),
  ('net_income', 'NetIncomeLoss', 1),
  ('eps_diluted', 'EarningsPerShareDiluted', 1),
  ('research_and_development', 'ResearchAndDevelopmentExpense', 1),
  ('depreciation_and_amortization', 'DepreciationDepletionAndAmortization', 1),
  ('depreciation_and_amortization', 'DepreciationAndAmortization', 2),
  ('depreciation_and_amortization', 'DepreciationAmortizationAndAccretionNet', 3),
  ('operating_cash_flow', 'NetCashProvidedByUsedInOperatingActivities', 1),
  ('capital_expenditure', 'PaymentsToAcquirePropertyPlantAndEquipment', 1),
  ('capital_expenditure', 'PaymentsToAcquireProductiveAssets', 2),
  ('dividends_paid', 'PaymentsOfDividends', 1),
  ('dividends_paid', 'PaymentsOfDividendsCommonStock', 2),
  ('share_repurchases', 'PaymentsForRepurchaseOfCommonStock', 1),
  ('total_assets', 'Assets', 1),
  ('current_assets', 'AssetsCurrent', 1),
  ('total_liabilities', 'Liabilities', 1),
  ('current_liabilities', 'LiabilitiesCurrent', 1),
  ('stockholders_equity', 'StockholdersEquity', 1),
  ('cash_and_equivalents', 'CashAndCashEquivalentsAtCarryingValue', 1),
  ('inventory', 'InventoryNet', 1),
  ('inventory', 'InventoryFinishedGoodsNetOfReserves', 2),
  ('inventory', 'InventoryNetOfAllowancesCustomerAdvancesAndProgressBillings', 3),
  ('accounts_receivable', 'AccountsReceivableNetCurrent', 1),
  ('accounts_receivable', 'ReceivablesNetCurrent', 2),
  ('accounts_receivable', 'AccountsNotesAndLoansReceivableNetCurrent', 3),
  ('property_plant_equipment_net', 'PropertyPlantAndEquipmentNet', 1),
  ('property_plant_equipment_net',
   'PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization', 2),
  ('accounts_payable', 'AccountsPayableCurrent', 1),
  ('accounts_payable', 'AccountsPayableTradeCurrent', 2),
  ('long_term_debt', 'LongTermDebt', 1),
  ('long_term_debt', 'LongTermDebtNoncurrent', 2),
  ('long_term_debt', 'LongTermDebtAndCapitalLeaseObligations', 3);

COPY companies FROM '/docker-entrypoint-initdb.d/companies.csv' WITH (FORMAT csv, HEADER);
COPY facts FROM '/docker-entrypoint-initdb.d/facts.csv' WITH (FORMAT csv, HEADER);

-- One value per company, metric and year. The two views differ in which report wins when a later one changed the
-- figure: the first (what the filing of that year says) or the latest (what the company says today).
CREATE VIEW annual_metrics AS
SELECT DISTINCT ON (f.cik, m.metric, f.period_end)
       c.name AS company, c.ticker, m.metric, f.period_start, f.period_end,
       extract(year FROM f.period_end)::integer AS period_end_year, f.value, f.unit, f.tag, f.filed
FROM facts f JOIN metric_tags m USING (tag) JOIN companies c USING (cik)
WHERE f.period_start IS NULL OR f.period_end - f.period_start BETWEEN 350 AND 380   -- a year, not a quarter
ORDER BY f.cik, m.metric, f.period_end, m.priority, f.filed, f.accession;

CREATE VIEW annual_metrics_restated AS
SELECT DISTINCT ON (f.cik, m.metric, f.period_end)
       c.name AS company, c.ticker, m.metric, f.period_start, f.period_end,
       extract(year FROM f.period_end)::integer AS period_end_year, f.value, f.unit, f.tag, f.filed
FROM facts f JOIN metric_tags m USING (tag) JOIN companies c USING (cik)
WHERE f.period_start IS NULL OR f.period_end - f.period_start BETWEEN 350 AND 380
ORDER BY f.cik, m.metric, f.period_end, m.priority, f.filed DESC, f.accession DESC;

COMMENT ON VIEW annual_metrics IS 'Yearly figures as first reported, one row per company, metric and year. Matches the filing of that year. Use this unless asked for restated figures. Not every company reports every metric.';
COMMENT ON COLUMN annual_metrics.metric IS 'One of: revenue, cost_of_revenue, gross_profit, operating_income, net_income, eps_diluted, research_and_development, depreciation_and_amortization, operating_cash_flow, capital_expenditure, dividends_paid, share_repurchases, total_assets, current_assets, total_liabilities, current_liabilities, stockholders_equity, cash_and_equivalents, inventory, accounts_receivable, property_plant_equipment_net, accounts_payable, long_term_debt.';
COMMENT ON COLUMN annual_metrics.period_end_year IS 'The fiscal year: the calendar year in which it ended.';
COMMENT ON COLUMN annual_metrics.value IS 'In the unit given by unit: whole US dollars, or dollars per share.';
COMMENT ON VIEW annual_metrics_restated IS 'The same with the latest figure instead: what the company says today about that year, after any restatement.';
COMMENT ON COLUMN annual_metrics_restated.period_end_year IS 'The fiscal year: the calendar year in which it ended.';

-- The login StateSync uses. It can read and nothing else.
CREATE ROLE reader LOGIN PASSWORD 'reader';
GRANT USAGE ON SCHEMA sec TO reader;
GRANT SELECT ON ALL TABLES IN SCHEMA sec TO reader;
