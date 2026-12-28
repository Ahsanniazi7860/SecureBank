-- =====================================================================
-- SecureBank - MySQL 8.0+ schema (generated from backend/models by
-- database/generate_schema.py - do not edit by hand).
--
-- Usage:
--   mysql -u root -p < database/schema.sql
--
-- All data is SIMULATED. CHECK constraints require MySQL 8.0.16 or newer.
-- =====================================================================
CREATE DATABASE IF NOT EXISTS securebank_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE securebank_ai;
SET FOREIGN_KEY_CHECKS = 0;


DROP TABLE IF EXISTS `users`;

CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	username VARCHAR(32) NOT NULL, 
	email VARCHAR(120) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	`role` VARCHAR(10) NOT NULL, 
	account_status VARCHAR(12) NOT NULL, 
	failed_logins INTEGER NOT NULL, 
	locked_until DATETIME, 
	last_login_at DATETIME, 
	previous_login_at DATETIME, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_users_role CHECK (role IN ('user','admin')), 
	CONSTRAINT ck_users_status CHECK (account_status IN ('active','suspended','locked'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE UNIQUE INDEX ix_users_email ON users (email);
CREATE INDEX ix_users_role ON users (`role`);
CREATE UNIQUE INDEX ix_users_username ON users (username);

DROP TABLE IF EXISTS `accounts`;

CREATE TABLE accounts (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	account_number VARCHAR(24) NOT NULL, 
	account_title VARCHAR(80), 
	account_type VARCHAR(10) NOT NULL, 
	balance NUMERIC(14, 2) NOT NULL, 
	currency VARCHAR(3) NOT NULL, 
	status VARCHAR(10) NOT NULL, 
	opened_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_accounts_balance_nonneg CHECK (balance >= 0), 
	CONSTRAINT ck_accounts_type CHECK (account_type IN ('savings','current')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (account_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_accounts_user_id ON accounts (user_id);

DROP TABLE IF EXISTS `admin_activity_logs`;

CREATE TABLE admin_activity_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	admin_id INTEGER, 
	action VARCHAR(255) NOT NULL, 
	target VARCHAR(120), 
	timestamp DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(admin_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_admin_activity_logs_admin_id ON admin_activity_logs (admin_id);
CREATE INDEX ix_admin_activity_logs_timestamp ON admin_activity_logs (timestamp);

DROP TABLE IF EXISTS `behavior_consents`;

CREATE TABLE behavior_consents (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	version VARCHAR(10) NOT NULL, 
	granted BOOL NOT NULL, 
	decided_at DATETIME NOT NULL, 
	revoked_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_behavior_consents_user_id ON behavior_consents (user_id);

DROP TABLE IF EXISTS `behavior_deletion_requests`;

CREATE TABLE behavior_deletion_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	requested_at DATETIME NOT NULL, 
	records_deleted INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_behavior_deletion_requests_user_id ON behavior_deletion_requests (user_id);

DROP TABLE IF EXISTS `beneficiaries`;

CREATE TABLE beneficiaries (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	nickname VARCHAR(40), 
	bank_name VARCHAR(60) NOT NULL, 
	account_number VARCHAR(24) NOT NULL, 
	is_same_bank BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_beneficiary_user_acct UNIQUE (user_id, account_number), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_beneficiaries_user_id ON beneficiaries (user_id);

DROP TABLE IF EXISTS `budgets`;

CREATE TABLE budgets (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	category VARCHAR(24) NOT NULL, 
	monthly_limit NUMERIC(12, 2) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_budget_user_cat UNIQUE (user_id, category), 
	CONSTRAINT ck_budget_limit CHECK (monthly_limit > 0), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_budgets_user_id ON budgets (user_id);

DROP TABLE IF EXISTS `complaints`;

CREATE TABLE complaints (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	reference VARCHAR(20) NOT NULL, 
	category VARCHAR(30) NOT NULL, 
	subject VARCHAR(120) NOT NULL, 
	message TEXT NOT NULL, 
	status VARCHAR(12) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (reference)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_complaints_user_id ON complaints (user_id);

DROP TABLE IF EXISTS `login_history`;

CREATE TABLE login_history (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER, 
	username_attempted VARCHAR(64), 
	success BOOL NOT NULL, 
	reason VARCHAR(60), 
	ip_masked VARCHAR(45), 
	device VARCHAR(80), 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_login_history_created_at ON login_history (created_at);
CREATE INDEX ix_login_history_user_id ON login_history (user_id);

DROP TABLE IF EXISTS `notifications`;

CREATE TABLE notifications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	title VARCHAR(120) NOT NULL, 
	message VARCHAR(400) NOT NULL, 
	is_read BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_notifications_created_at ON notifications (created_at);
CREATE INDEX ix_notifications_is_read ON notifications (is_read);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);

DROP TABLE IF EXISTS `password_resets`;

CREATE TABLE password_resets (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	code_hash VARCHAR(64) NOT NULL, 
	created_at DATETIME NOT NULL, 
	expires_at DATETIME NOT NULL, 
	attempts INTEGER NOT NULL, 
	used_at DATETIME, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_password_resets_user_id ON password_resets (user_id);

DROP TABLE IF EXISTS `savings_goals`;

CREATE TABLE savings_goals (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	name VARCHAR(80) NOT NULL, 
	target_amount NUMERIC(14, 2) NOT NULL, 
	saved_amount NUMERIC(14, 2) NOT NULL, 
	target_date DATE, 
	status VARCHAR(10) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_goal_target CHECK (target_amount > 0), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_savings_goals_user_id ON savings_goals (user_id);

DROP TABLE IF EXISTS `sessions`;

CREATE TABLE sessions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	token VARCHAR(64) NOT NULL, 
	login_time DATETIME NOT NULL, 
	last_activity DATETIME NOT NULL, 
	logout_time DATETIME, 
	session_status VARCHAR(12) NOT NULL, 
	risk_level VARCHAR(8) NOT NULL, 
	risk_score FLOAT NOT NULL, 
	verification_required BOOL NOT NULL, 
	restricted BOOL NOT NULL, 
	verified_at DATETIME, 
	ip_masked VARCHAR(45), 
	device VARCHAR(80), 
	PRIMARY KEY (id), 
	CONSTRAINT ck_sessions_status CHECK (session_status IN ('active','ended','expired','terminated')), 
	CONSTRAINT ck_sessions_risk CHECK (risk_level IN ('low','medium','high')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	UNIQUE (token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_sessions_user_status ON sessions (user_id, session_status);

DROP TABLE IF EXISTS `user_profiles`;

CREATE TABLE user_profiles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	full_name VARCHAR(80), 
	phone VARCHAR(20), 
	city VARCHAR(60), 
	pin_hash VARCHAR(255), 
	notification_prefs TEXT, 
	pending_email VARCHAR(120), 
	pending_email_code_hash VARCHAR(128), 
	pending_email_expires DATETIME, 
	updated_at DATETIME, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

DROP TABLE IF EXISTS `behavioral_records`;

CREATE TABLE behavioral_records (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	session_id INTEGER NOT NULL, 
	average_typing_interval FLOAT, 
	typing_variation FLOAT, 
	typing_speed FLOAT, 
	average_click_interval FLOAT, 
	click_variation FLOAT, 
	navigation_frequency FLOAT, 
	avg_page_time FLOAT, 
	idle_time FLOAT, 
	interaction_frequency FLOAT, 
	key_count INTEGER, 
	click_count INTEGER, 
	window_seconds FLOAT, 
	scored BOOL, 
	ml_raw_score FLOAT, 
	ml_risk FLOAT, 
	deviation_risk FLOAT, 
	risk_score FLOAT, 
	risk_category VARCHAR(8), 
	recorded_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_behavior_session_time ON behavioral_records (session_id, recorded_at);
CREATE INDEX ix_behavioral_records_recorded_at ON behavioral_records (recorded_at);

DROP TABLE IF EXISTS `cards`;

CREATE TABLE cards (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	last4 VARCHAR(4) NOT NULL, 
	holder_name VARCHAR(60) NOT NULL, 
	expiry VARCHAR(5) NOT NULL, 
	is_active BOOL NOT NULL, 
	is_frozen BOOL NOT NULL, 
	online_enabled BOOL NOT NULL, 
	daily_limit NUMERIC(12, 2) NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_cards_user_id ON cards (user_id);

DROP TABLE IF EXISTS `security_events`;

CREATE TABLE security_events (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	session_id INTEGER, 
	user_id INTEGER, 
	event_type VARCHAR(40) NOT NULL, 
	risk_score FLOAT NOT NULL, 
	risk_category VARCHAR(8) NOT NULL, 
	anomaly_status VARCHAR(12) NOT NULL, 
	applied_response VARCHAR(60) NOT NULL, 
	details TEXT, 
	explanation TEXT, 
	acknowledged BOOL NOT NULL, 
	event_timestamp DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_events_category CHECK (risk_category IN ('low','medium','high')), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_security_events_event_timestamp ON security_events (event_timestamp);
CREATE INDEX ix_security_events_risk_category ON security_events (risk_category);
CREATE INDEX ix_security_events_session_id ON security_events (session_id);
CREATE INDEX ix_security_events_user_id ON security_events (user_id);

DROP TABLE IF EXISTS `verification_records`;

CREATE TABLE verification_records (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	session_id INTEGER NOT NULL, 
	user_id INTEGER, 
	verification_status VARCHAR(10) NOT NULL, 
	verification_method VARCHAR(30) NOT NULL, 
	purpose VARCHAR(60), 
	code_hash VARCHAR(128), 
	attempts INTEGER NOT NULL, 
	expires_at DATETIME, 
	completed_at DATETIME, 
	timestamp DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_verif_status CHECK (verification_status IN ('pending','verified','failed','expired')), 
	FOREIGN KEY(session_id) REFERENCES sessions (id) ON DELETE CASCADE, 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_verification_records_session_id ON verification_records (session_id);
CREATE INDEX ix_verification_records_timestamp ON verification_records (timestamp);
CREATE INDEX ix_verification_records_user_id ON verification_records (user_id);

DROP TABLE IF EXISTS `transactions`;

CREATE TABLE transactions (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	account_id INTEGER NOT NULL, 
	card_id INTEGER, 
	transaction_type VARCHAR(24) NOT NULL, 
	direction VARCHAR(6) NOT NULL, 
	amount NUMERIC(14, 2) NOT NULL, 
	fee NUMERIC(10, 2) NOT NULL, 
	balance_after NUMERIC(14, 2), 
	description VARCHAR(200), 
	category VARCHAR(24), 
	counterparty VARCHAR(120), 
	reference VARCHAR(24) NOT NULL, 
	transaction_status VARCHAR(12) NOT NULL, 
	meta TEXT, 
	risk_category VARCHAR(8), 
	is_simulated BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_tx_amount_positive CHECK (amount > 0), 
	CONSTRAINT ck_tx_direction CHECK (direction IN ('debit','credit')), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(card_id) REFERENCES cards (id) ON DELETE SET NULL, 
	UNIQUE (reference)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE INDEX ix_transactions_account_id ON transactions (account_id);
CREATE INDEX ix_transactions_card_id ON transactions (card_id);
CREATE INDEX ix_transactions_category ON transactions (category);
CREATE INDEX ix_transactions_created_at ON transactions (created_at);
CREATE INDEX ix_transactions_transaction_type ON transactions (transaction_type);
CREATE INDEX ix_tx_user_created ON transactions (user_id, created_at);

SET FOREIGN_KEY_CHECKS = 1;
