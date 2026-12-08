"use strict";

const $ = (id) => document.getElementById(id);

let token = localStorage.getItem("mini-bank-token") || "";
let currentUser = null;
let accounts = [];
let selectedAccountId = null;
let lastLoanParams = null;

function formatMoney(cents, currency = "CAD") {
  const value = (Number(cents || 0) / 100).toLocaleString("en-CA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${value} ${currency}`;
}

function showMessage(element, text, type = "error") {
  element.textContent = text;
  element.className = `message ${type}`;
  element.hidden = false;
  if (type === "success") {
    setTimeout(() => { element.hidden = true; }, 6000);
  }
}

function hideMessage(element) {
  element.hidden = true;
  element.textContent = "";
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  const response = await fetch(path, { ...options, headers });
  let data = {};
  try { data = await response.json(); } catch (_) { /* empty response */ }
  if (!response.ok) {
    throw new Error(data.error || `Server error ${response.status}.`);
  }
  return data;
}

function postJSON(path, body) {
  return api(path, { method: "POST", body: JSON.stringify(body) });
}

function validAmountText(text) {
  const clean = String(text || "").trim();
  if (!clean) return "The amount is empty. Example: 25.50";
  const number = Number(clean.replace(/\s/g, "").replace(",", "."));
  if (!Number.isFinite(number) || number <= 0) {
    return "Invalid amount: enter a number greater than zero, for example 25.50.";
  }
  return null;
}

function selectedAccount() {
  return accounts.find((a) => a.id === selectedAccountId) || null;
}

function accountLabel(account) {
  const status = account.status === "blocked" ? " · blocked" : "";
  return `${account.name} (${account.currency}) — ${formatMoney(account.balanceCents, account.currency)}${status}`;
}

function renderAccounts(newList, preferredId = null) {
  if (Array.isArray(newList)) accounts = newList;

  const totals = { CAD: 0, USD: 0 };
  for (const a of accounts) totals[a.currency] = (totals[a.currency] || 0) + a.balanceCents;
  $("totals").textContent =
    `Total: ${formatMoney(totals.CAD, "CAD")} · ${formatMoney(totals.USD, "USD")}`;

  const container = $("accounts");
  container.textContent = "";
  $("no-account").hidden = accounts.length > 0;

  if (!accounts.some((a) => a.id === selectedAccountId)) {
    selectedAccountId = preferredId ?? accounts[0]?.id ?? null;
  }
  if (preferredId && accounts.some((a) => a.id === preferredId)) {
    selectedAccountId = preferredId;
  }

  for (const account of accounts) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "account" +
      (account.id === selectedAccountId ? " selected" : "") +
      (account.status === "blocked" ? " blocked" : "");
    const name = document.createElement("span");
    name.className = "name";
    name.textContent = account.name;
    const details = document.createElement("span");
    details.className = "details";
    details.textContent =
      `${account.typeLabel} · ${account.currency} · ` +
      `${formatMoney(account.balanceCents, account.currency)} · ${account.status}`;
    button.append(name, details);
    button.addEventListener("click", () => {
      selectedAccountId = account.id;
      renderAccounts();
    });
    container.appendChild(button);
  }

  renderOperations();
}

async function renderOperations() {
  const account = selectedAccount();
  const section = $("operation-card");
  if (!account) {
    $("selected-title").textContent = "Operation";
    $("selected-balance").textContent = "No account selected.";
    $("transfer-destination").textContent = "";
    $("history").textContent = "";
    $("no-history").hidden = false;
    return;
  }
  section.hidden = false;
  $("selected-title").textContent = account.name;
  $("selected-balance").textContent =
    `${formatMoney(account.balanceCents, account.currency)} · ${account.typeLabel} · ${account.status}`;

  // Life Bank bank card (masked number, like in a real app).
  const cardEl = $("bank-card");
  if (currentUser?.maskedCardNumber) {
    cardEl.hidden = false;
    $("bank-card-number").textContent = currentUser.maskedCardNumber;
    $("bank-card-holder").textContent = (currentUser.displayName || "Customer").toUpperCase();
    $("bank-card-balance").textContent = formatMoney(account.balanceCents, account.currency);
  } else {
    cardEl.hidden = true;
  }

  const select = $("transfer-destination");
  const current = select.value;
  select.textContent = "";
  for (const other of accounts) {
    if (other.id === account.id) continue;
    const option = document.createElement("option");
    option.value = String(other.id);
    option.textContent = accountLabel(other);
    select.appendChild(option);
  }
  if (accounts.some((a) => String(a.id) === current && a.id !== account.id)) {
    select.value = current;
  }

  try {
    const data = await api(`/api/accounts/${account.id}/history?limit=50`);
    renderHistory(data.operations || []);
  } catch (error) {
    showMessage($("main-message"), error.message);
  }
}

const signs = {
  deposit: "+",
  transfer_in: "+",
  conversion_in: "+",
};

function renderHistory(operations) {
  const list = $("history");
  list.textContent = "";
  $("no-history").hidden = operations.length > 0;
  for (const op of [...operations].reverse()) {
    const li = document.createElement("li");
    const desc = document.createElement("span");
    desc.className = "desc";
    desc.textContent = `${signs[op.type] || "-"}${formatMoney(op.amountCents, op.currency)} — ${op.description}`;
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = `${op.date} · balance after: ${formatMoney(op.balanceAfterCents, op.currency)}`;
    li.append(desc, meta);
    list.appendChild(li);
  }
}

function enterApp(data) {
  token = data.token || token;
  currentUser = data.user || null;
  if (data.token) localStorage.setItem("mini-bank-token", token);
  $("user-name").textContent = data.user
    ? `Hello, ${data.user.displayName}`
    : "Session";
  $("login-screen").hidden = true;
  $("main-screen").hidden = false;
  renderAccounts(data.accounts || []);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function restoreSession() {
  if (!token) return;
  try {
    const data = await api("/api/accounts");
    currentUser = data.user || null;
    $("login-screen").hidden = true;
    $("main-screen").hidden = false;
    $("user-name").textContent = currentUser
      ? `Hello, ${currentUser.displayName}`
      : "Session restored";
    renderAccounts(data.accounts || []);
  } catch (_) {
    token = "";
    localStorage.removeItem("mini-bank-token");
  }
}

async function handleAmountAndOperation(button, path, buildBody, confirmText) {
  const account = selectedAccount();
  const messageElement = $("main-message");
  hideMessage(messageElement);
  if (!account) {
    showMessage(messageElement, "First choose an account in the list.");
    return;
  }
  const amount = $("op-amount").value.trim();
  const amountError = validAmountText(amount);
  if (amountError) {
    showMessage(messageElement, amountError);
    $("op-amount").focus();
    return;
  }
  const confirmationText = confirmText(account, amount);
  if (confirmationText && !window.confirm(confirmationText)) return;

  button.disabled = true;
  try {
    const body = buildBody(account, amount);
    const data = await postJSON(path, body);
    showMessage(messageElement, data.message || "Operation successful.", "success");
    renderAccounts(data.accounts, account.id);
  } catch (error) {
    showMessage(messageElement, error.message);
  } finally {
    button.disabled = false;
  }
}

// ---------------------------------------------------------------------
// Login / creation / recovery
// ---------------------------------------------------------------------

// Automatic formatting of the card number in groups of four.
$("login-card").addEventListener("input", (event) => {
  const digits = event.target.value.replace(/\D/g, "").slice(0, 19);
  event.target.value = digits.replace(/(\d{4})(?=\d)/g, "$1 ");
});

$("btn-login").addEventListener("click", async () => {
  const element = $("login-message");
  hideMessage(element);
  const cardNumber = $("login-card").value.replace(/\D/g, "");
  if (cardNumber.length < 13) {
    showMessage(element, "Invalid card number: it must have at least 13 digits. Demo example: 4556 1234 5678 9010");
    $("login-card").focus();
    return;
  }
  const button = $("btn-login");
  button.disabled = true;
  try {
    const data = await postJSON("/api/login", {
      cardNumber: cardNumber,
      password: $("login-password").value,
    });
    enterApp(data);
  } catch (error) {
    showMessage(element, error.message);
  } finally {
    button.disabled = false;
  }
});

$("btn-create").addEventListener("click", async () => {
  const element = $("login-message");
  hideMessage(element);
  try {
    const data = await postJSON("/api/create-profile", {
      displayName: $("create-display").value.trim(),
      username: $("create-username").value.trim(),
      password: $("create-password").value,
      question: $("create-question").value.trim(),
      answer: $("create-answer").value.trim(),
    });
    showMessage(
      element,
      `Profile "${data.user.username}" created. Your fictional card: ${data.user.cardNumber || "(see the server)"}. Log in above.`,
      "success"
    );
    if (data.user.cardNumber) {
      $("login-card").value = data.user.cardNumber;
    }
    $("login-password").value = $("create-password").value;
  } catch (error) {
    showMessage(element, error.message);
  }
});

$("btn-recover-question").addEventListener("click", async () => {
  const element = $("login-message");
  hideMessage(element);
  try {
    const data = await postJSON("/api/recover/question", {
      username: $("recover-username").value.trim(),
    });
    const p = $("recover-question");
    p.textContent = `Question: ${data.question}`;
    p.hidden = false;
  } catch (error) {
    showMessage(element, error.message);
  }
});

$("btn-recover-reset").addEventListener("click", async () => {
  const element = $("login-message");
  hideMessage(element);
  try {
    await postJSON("/api/recover/reset", {
      username: $("recover-username").value.trim(),
      answer: $("recover-answer").value.trim(),
      newPassword: $("recover-new-password").value,
    });
    showMessage(element, "Password reset. Log in with your card and the new password.", "success");
    if ($("recover-username").value.trim().toLowerCase() === "demo") {
      $("login-card").value = "4556 1234 5678 9010";
    }
    $("login-password").value = $("recover-new-password").value;
  } catch (error) {
    showMessage(element, error.message);
  }
});

$("btn-logout").addEventListener("click", async () => {
  try { await postJSON("/api/logout", {}); } catch (_) { /* local session closed anyway */ }
  token = "";
  localStorage.removeItem("mini-bank-token");
  currentUser = null;
  accounts = [];
  selectedAccountId = null;
  $("main-screen").hidden = true;
  $("login-screen").hidden = false;
  $("login-password").value = "";
  window.scrollTo({ top: 0 });
});

// ---------------------------------------------------------------------
// Operations on the selected account
// ---------------------------------------------------------------------

$("btn-deposit").addEventListener("click", (event) => {
  handleAmountAndOperation(
    event.currentTarget,
    "/api/deposit",
    (account, amount) => ({ accountId: account.id, amount: amount }),
    (account, amount) =>
      `Deposit ${amount} ${account.currency} into "${account.name}"?\n` +
      `Current balance: ${formatMoney(account.balanceCents, account.currency)}`
  );
});

$("btn-withdraw").addEventListener("click", (event) => {
  handleAmountAndOperation(
    event.currentTarget,
    "/api/withdraw",
    (account, amount) => ({ accountId: account.id, amount: amount }),
    (account, amount) =>
      `Withdraw ${amount} ${account.currency} from "${account.name}"?\n` +
      `Current balance: ${formatMoney(account.balanceCents, account.currency)}\n` +
      `Per-operation limit: ${formatMoney(account.debitLimitCents, account.currency)}`
  );
});

$("btn-pay-bill").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  hideMessage(element);
  const account = selectedAccount();
  if (!account) { showMessage(element, "First choose an account."); return; }
  const payee = $("bill-payee").value.trim();
  if (!payee) { showMessage(element, "Enter the bill payee, for example Hydro-Quebec (fictional)."); $("bill-payee").focus(); return; }
  const amount = $("op-amount").value.trim();
  const amountError = validAmountText(amount);
  if (amountError) { showMessage(element, amountError); $("op-amount").focus(); return; }
  if (!window.confirm(
    `Pay ${amount} ${account.currency} to ${payee} from "${account.name}"?\n` +
    `Current balance: ${formatMoney(account.balanceCents, account.currency)}`
  )) return;
  button.disabled = true;
  try {
    const data = await postJSON("/api/pay-bill", {
      accountId: account.id,
      amount: amount,
      payee,
      reference: $("bill-reference").value.trim(),
    });
    showMessage(element, data.message, "success");
    renderAccounts(data.accounts, account.id);
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

$("btn-transfer").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  hideMessage(element);
  const source = selectedAccount();
  if (!source) { showMessage(element, "First choose the source account by touching it in the list."); return; }
  const destinationId = Number($("transfer-destination").value);
  const destination = accounts.find((a) => a.id === destinationId);
  if (!destination) { showMessage(element, "Choose a different destination account."); return; }
  const amount = $("op-amount").value.trim();
  const amountError = validAmountText(amount);
  if (amountError) { showMessage(element, amountError); $("op-amount").focus(); return; }
  const conversion = source.currency !== destination.currency;
  if (!window.confirm(
    `${conversion ? "Convert/transfer" : "Transfer"} ${amount} ${source.currency}?\n` +
    `From: ${source.name}\nTo: ${destination.name} (${destination.currency})\n` +
    (conversion ? "The received amount will be converted at the fixed rate 1 USD = 1.36 CAD.\n" : "") +
    `Current source balance: ${formatMoney(source.balanceCents, source.currency)}`
  )) return;
  button.disabled = true;
  try {
    const data = await postJSON("/api/transfer", {
      sourceId: source.id,
      destinationId: destination.id,
      amount: amount,
    });
    showMessage(element, data.message, "success");
    renderAccounts(data.accounts, source.id);
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

// ---------------------------------------------------------------------
// Opening an account
// ---------------------------------------------------------------------

$("btn-open-account").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  hideMessage(element);
  const depositText = $("new-account-deposit").value.trim();
  if (depositText && validAmountText(depositText)) {
    showMessage(element, validAmountText(depositText));
    $("new-account-deposit").focus();
    return;
  }
  button.disabled = true;
  try {
    const data = await postJSON("/api/accounts", {
      name: $("new-account-name").value.trim(),
      accountType: $("new-account-type").value,
      currency: $("new-account-currency").value,
      initialDeposit: depositText || "0",
    });
    showMessage(element, data.message, "success");
    renderAccounts(data.accounts, data.account?.id ?? null);
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

// ---------------------------------------------------------------------
// Loan and conversion
// ---------------------------------------------------------------------

function loanParamsFromForm() {
  const principal = $("loan-principal").value.trim();
  const amountError = validAmountText(principal);
  if (amountError) throw new Error(amountError);
  const rate = $("loan-rate").value.trim();
  if (!rate || !Number.isFinite(Number(rate.replace(",", ".")))) {
    throw new Error("Invalid annual rate. Enter a percentage, for example 6.5.");
  }
  const months = Number.parseInt($("loan-months").value.trim(), 10);
  if (!Number.isInteger(months) || months < 6 || months > 120) {
    throw new Error("Invalid term: it must be between 6 and 120 months.");
  }
  return { principal, annualRatePercent: rate, months: months };
}

function simulationText(s) {
  const lines = [
    `Planned monthly payment: ${formatMoney(s.monthlyPaymentCents, "CAD")}`,
    `Total interest: ${formatMoney(s.totalInterestCents, "CAD")}`,
    `Total repayments: ${formatMoney(s.totalCents, "CAD")}`,
    "",
    "First installments:",
  ];
  for (const e of s.schedule.slice(0, 6)) {
    lines.push(
      `Month ${e.month} — payment ${formatMoney(e.paymentCents, "CAD")} ` +
      `(interest ${formatMoney(e.interestCents, "CAD")}, principal ${formatMoney(e.principalCents, "CAD")})`
    );
  }
  const last = s.schedule[s.schedule.length - 1];
  lines.push("", `Last installment (month ${last.month}): ${formatMoney(last.paymentCents, "CAD")}`);
  return lines.join("\n");
}

$("btn-loan-calculate").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  hideMessage(element);
  button.disabled = true;
  try {
    lastLoanParams = loanParamsFromForm();
    const data = await postJSON("/api/loan/calculate", lastLoanParams);
    const zone = $("loan-result");
    zone.textContent = simulationText(data.simulation);
    zone.hidden = false;
    $("btn-loan-save").hidden = false;
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

$("btn-loan-save").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  if (!lastLoanParams) {
    showMessage(element, "First calculate a simulation.");
    return;
  }
  button.disabled = true;
  try {
    await postJSON("/api/loan/save", lastLoanParams);
    showMessage(element, "Simulation saved. No amount was deposited into the account.", "success");
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

$("btn-convert").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const element = $("main-message");
  hideMessage(element);
  const amount = $("convert-amount").value.trim();
  const amountError = validAmountText(amount);
  if (amountError) { showMessage(element, amountError); $("convert-amount").focus(); return; }
  const [from, to] = $("convert-direction").value.split("-");
  button.disabled = true;
  try {
    const data = await postJSON("/api/convert", { amount: amount, from: from, to: to });
    const zone = $("convert-result");
    zone.textContent =
      `${formatMoney(data.amountCents, data.from)} = ` +
      `${formatMoney(data.convertedCents, data.to)} (${data.rate})`;
    zone.hidden = false;
  } catch (error) {
    showMessage(element, error.message);
  } finally { button.disabled = false; }
});

// session restoration if a token already exists
restoreSession();
