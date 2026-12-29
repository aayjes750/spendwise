-- SpendWise card database (Postgres). Safe to run more than once.

CREATE TABLE IF NOT EXISTS cards (
    id                            text PRIMARY KEY,
    name                          text NOT NULL UNIQUE,
    issuer                        text NOT NULL,
    annual_fee                    double precision NOT NULL DEFAULT 0 CHECK (annual_fee >= 0),
    annual_fee_waived_first_year  boolean NOT NULL DEFAULT false,
    credits                       double precision NOT NULL DEFAULT 0 CHECK (credits >= 0),
    credits_category              text,
    signup_bonus_value            double precision NOT NULL DEFAULT 0 CHECK (signup_bonus_value >= 0),
    signup_bonus_spend_requirement double precision NOT NULL DEFAULT 0 CHECK (signup_bonus_spend_requirement >= 0),
    signup_bonus_timeline_months  double precision NOT NULL DEFAULT 12 CHECK (signup_bonus_timeline_months >= 0),
    point_valuation               double precision NOT NULL DEFAULT 0.01 CHECK (point_valuation > 0),
    first_year_multiplier         double precision NOT NULL DEFAULT 1 CHECK (first_year_multiplier >= 1),
    spending_cap_category         text,
    spending_cap_limit            double precision CHECK (spending_cap_limit > 0),
    reward_rate_after_cap         double precision CHECK (reward_rate_after_cap BETWEEN 0 AND 1),
    bonus_eligible_categories     text[],
    is_business                   boolean NOT NULL DEFAULT false,
    is_student                    boolean NOT NULL DEFAULT false,
    is_active                     boolean NOT NULL DEFAULT true,  -- false = closed to new applicants
    note                          text,
    source_url                    text,
    last_verified                 date                            -- null = a detail is unconfirmed
);

-- Added after the first release, so existing databases need it added.
ALTER TABLE cards ADD COLUMN IF NOT EXISTS ongoing_rates jsonb;  -- rates that apply after year one
ALTER TABLE cards ADD COLUMN IF NOT EXISTS network text;         -- null = varies or unconfirmed

CREATE TABLE IF NOT EXISTS reward_rates (
    card_id   text NOT NULL REFERENCES cards (id) ON DELETE CASCADE,
    category  text NOT NULL,
    rate      double precision NOT NULL CHECK (rate BETWEEN 0 AND 1),
    PRIMARY KEY (card_id, category)
);
