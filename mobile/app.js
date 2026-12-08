"use strict";

const $ = (id) => document.getElementById(id);

let jeton = localStorage.getItem("mini-banque-jeton") || "";
let utilisateurConnecte = null;
let comptes = [];
let compteSelectionneId = null;
let derniersParametresPret = null;

function formaterArgent(cents, devise = "CAD") {
  const valeur = (Number(cents || 0) / 100).toLocaleString("fr-CA", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return `${valeur} ${devise}`;
}

function afficherMessage(element, texte, type = "erreur") {
  element.textContent = texte;
  element.className = `message ${type}`;
  element.hidden = false;
  if (type === "succes") {
    setTimeout(() => { element.hidden = true; }, 6000);
  }
}

function masquerMessage(element) {
  element.hidden = true;
  element.textContent = "";
}

async function api(chemin, options = {}) {
  const entetes = { "Content-Type": "application/json" };
  if (jeton) entetes.Authorization = `Bearer ${jeton}`;
  const reponse = await fetch(chemin, { ...options, headers: entetes });
  let donnees = {};
  try { donnees = await reponse.json(); } catch (_) { /* réponse vide */ }
  if (!reponse.ok) {
    throw new Error(donnees.error || `Erreur ${reponse.status} du serveur.`);
  }
  return donnees;
}

function postJSON(chemin, corps) {
  return api(chemin, { method: "POST", body: JSON.stringify(corps) });
}

function montantTexteValide(texte) {
  const propre = String(texte || "").trim();
  if (!propre) return "Le montant est vide. Exemple : 25,50";
  const nombre = Number(propre.replace(/\s/g, "").replace(",", "."));
  if (!Number.isFinite(nombre) || nombre <= 0) {
    return "Montant invalide : entre un nombre supérieur à zéro, par exemple 25,50.";
  }
  return null;
}

function compteSelectionne() {
  return comptes.find((c) => c.id === compteSelectionneId) || null;
}

function libelleCompte(compte) {
  const statut = compte.statut === "bloque" ? " · bloqué" : "";
  return `${compte.nom} (${compte.devise}) — ${formaterArgent(compte.soldeCents, compte.devise)}${statut}`;
}

function rendreComptes(nouvelleListe, idPrefere = null) {
  if (Array.isArray(nouvelleListe)) comptes = nouvelleListe;

  const totals = { CAD: 0, USD: 0 };
  for (const c of comptes) totals[c.devise] = (totals[c.devise] || 0) + c.soldeCents;
  $("totals").textContent =
    `Total : ${formaterArgent(totals.CAD, "CAD")} · ${formaterArgent(totals.USD, "USD")}`;

  const conteneur = $("accounts");
  conteneur.textContent = "";
  $("no-account").hidden = comptes.length > 0;

  if (!comptes.some((c) => c.id === compteSelectionneId)) {
    compteSelectionneId = idPrefere ?? comptes[0]?.id ?? null;
  }
  if (idPrefere && comptes.some((c) => c.id === idPrefere)) {
    compteSelectionneId = idPrefere;
  }

  for (const compte of comptes) {
    const bouton = document.createElement("button");
    bouton.type = "button";
    bouton.className = "compte" +
      (compte.id === compteSelectionneId ? " selectionne" : "") +
      (compte.statut === "bloque" ? " bloque" : "");
    const nom = document.createElement("span");
    nom.className = "nom";
    nom.textContent = compte.nom;
    const details = document.createElement("span");
    details.className = "details";
    details.textContent =
      `${compte.etiquetteType} · ${compte.devise} · ` +
      `${formaterArgent(compte.soldeCents, compte.devise)} · ${compte.statut}`;
    bouton.append(nom, details);
    bouton.addEventListener("click", () => {
      compteSelectionneId = compte.id;
      rendreComptes();
    });
    conteneur.appendChild(bouton);
  }

  rendreOperations();
}

async function rendreOperations() {
  const compte = compteSelectionne();
  const section = $("carte-operation");
  if (!compte) {
    $("selected-title").textContent = "Opération";
    $("selected-balance").textContent = "Aucun compte sélectionné.";
    $("transfer-destination").textContent = "";
    $("history").textContent = "";
    $("no-history").hidden = false;
    return;
  }
  section.hidden = false;
  $("selected-title").textContent = compte.nom;
  $("selected-balance").textContent =
    `${formaterArgent(compte.soldeCents, compte.devise)} · ${compte.etiquetteType} · ${compte.statut}`;

  // Carte bancaire Life Banque (numéro masqué, comme dans une vraie appli).
  const carteEl = $("bank-card");
  if (utilisateurConnecte?.numeroCarteMasque) {
    carteEl.hidden = false;
    $("bank-card-number").textContent = utilisateurConnecte.numeroCarteMasque;
    $("bank-card-holder").textContent = (utilisateurConnecte.nomAffiche || "Client").toUpperCase();
    $("bank-card-balance").textContent = formaterArgent(compte.soldeCents, compte.devise);
  } else {
    carteEl.hidden = true;
  }

  const select = $("transfer-destination");
  const actuel = select.value;
  select.textContent = "";
  for (const autre of comptes) {
    if (autre.id === compte.id) continue;
    const option = document.createElement("option");
    option.value = String(autre.id);
    option.textContent = libelleCompte(autre);
    select.appendChild(option);
  }
  if (comptes.some((c) => String(c.id) === actuel && c.id !== compte.id)) {
    select.value = actuel;
  }

  try {
    const donnees = await api(`/api/accounts/${compte.id}/history?limit=50`);
    rendreHistorique(donnees.operations || []);
  } catch (erreur) {
    afficherMessage($("message-principal"), erreur.message);
  }
}

const signes = {
  depot: "+",
  virement_entrant: "+",
  conversion_entrante: "+",
};

function rendreHistorique(operations) {
  const liste = $("history");
  liste.textContent = "";
  $("no-history").hidden = operations.length > 0;
  for (const op of [...operations].reverse()) {
    const li = document.createElement("li");
    const desc = document.createElement("span");
    desc.className = "desc";
    desc.textContent = `${signes[op.type] || "-"}${formaterArgent(op.montantCents, op.devise)} — ${op.description}`;
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = `${op.date} · solde après : ${formaterArgent(op.soldeApresCents, op.devise)}`;
    li.append(desc, meta);
    liste.appendChild(li);
  }
}

function entrerDansApplication(donnees) {
  jeton = donnees.token || jeton;
  utilisateurConnecte = donnees.utilisateur || null;
  if (donnees.token) localStorage.setItem("mini-banque-jeton", jeton);
  $("user-name").textContent = donnees.utilisateur
    ? `Bonjour, ${donnees.utilisateur.nomAffiche}`
    : "Session";
  $("ecran-connexion").hidden = true;
  $("ecran-principal").hidden = false;
  rendreComptes(donnees.comptes || []);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function restaurerSession() {
  if (!jeton) return;
  try {
    const donnees = await api("/api/accounts");
    utilisateurConnecte = donnees.utilisateur || null;
    $("ecran-connexion").hidden = true;
    $("ecran-principal").hidden = false;
    $("user-name").textContent = utilisateurConnecte
      ? `Bonjour, ${utilisateurConnecte.nomAffiche}`
      : "Session restaurée";
    rendreComptes(donnees.comptes || []);
  } catch (_) {
    jeton = "";
    localStorage.removeItem("mini-banque-jeton");
  }
}

async function gererMontantEtOperation(bouton, chemin, construireCorps, confirmerTexte) {
  const compte = compteSelectionne();
  const elementMessage = $("message-principal");
  masquerMessage(elementMessage);
  if (!compte) {
    afficherMessage(elementMessage, "Choisis d'abord un compte dans la liste.");
    return;
  }
  const montant = $("op-amount").value.trim();
  const erreurMontant = montantTexteValide(montant);
  if (erreurMontant) {
    afficherMessage(elementMessage, erreurMontant);
    $("op-amount").focus();
    return;
  }
  const texteConfirmation = confirmerTexte(compte, montant);
  if (texteConfirmation && !window.confirm(texteConfirmation)) return;

  bouton.disabled = true;
  try {
    const corps = construireCorps(compte, montant);
    const donnees = await postJSON(chemin, corps);
    afficherMessage(elementMessage, donnees.message || "Opération réussie.", "succes");
    rendreComptes(donnees.comptes, compte.id);
  } catch (erreur) {
    afficherMessage(elementMessage, erreur.message);
  } finally {
    bouton.disabled = false;
  }
}

// ---------------------------------------------------------------------
// Connexion / création / récupération
// ---------------------------------------------------------------------

// Formatage automatique du numéro de carte en groupes de quatre.
$("login-card").addEventListener("input", (evenement) => {
  const valeur = evenement.target.value;
  if (!/^[\d\s]*$/.test(valeur)) return; // ne pas toucher à un nom d'utilisateur
  const chiffres = valeur.replace(/\D/g, "").slice(0, 19);
  evenement.target.value = chiffres.replace(/(\d{4})(?=\d)/g, "$1 ");
});

$("btn-login").addEventListener("click", async () => {
  const element = $("message-connexion");
  masquerMessage(element);
  const identifiant = $("login-card").value.trim();
  const estCarte = /^[\d\s-]+$/.test(identifiant);
  const numeroCarte = identifiant.replace(/\D/g, "");
  if (estCarte && numeroCarte.length < 13) {
    afficherMessage(element, "Numéro de carte invalide : il doit avoir au moins 13 chiffres. Exemple de démo : 4556 1234 5678 9010");
    $("login-card").focus();
    return;
  }
  if (!estCarte && identifiant.length < 3) {
    afficherMessage(element, "Entre ton nom d'utilisateur (3 caractères minimum) ou ton numéro de carte.");
    $("login-card").focus();
    return;
  }
  const bouton = $("btn-login");
  bouton.disabled = true;
  try {
    const donnees = await postJSON("/api/login", estCarte
      ? { cardNumber: numeroCarte, password: $("login-password").value }
      : { username: identifiant, password: $("login-password").value });
    entrerDansApplication(donnees);
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally {
    bouton.disabled = false;
  }
});

$("btn-create").addEventListener("click", async () => {
  const element = $("message-connexion");
  masquerMessage(element);
  try {
    const donnees = await postJSON("/api/create-profile", {
      displayName: $("create-display").value.trim(),
      username: $("create-username").value.trim(),
      password: $("create-password").value,
      question: $("create-question").value.trim(),
      answer: $("create-answer").value.trim(),
    });
    afficherMessage(
      element,
      `Profil « ${donnees.utilisateur.nomUtilisateur} » créé. Ta carte fictive : ${donnees.utilisateur.numeroCarte || "(voir le serveur)"}. Connecte-toi ci-dessus.`,
      "succes"
    );
    if (donnees.utilisateur.numeroCarte) {
      $("login-card").value = donnees.utilisateur.numeroCarte;
    }
    $("login-password").value = $("create-password").value;
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  }
});

$("btn-recover-question").addEventListener("click", async () => {
  const element = $("message-connexion");
  masquerMessage(element);
  try {
    const donnees = await postJSON("/api/recover/question", {
      username: $("recover-username").value.trim(),
    });
    const p = $("recover-question");
    p.textContent = `Question : ${donnees.question}`;
    p.hidden = false;
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  }
});

$("btn-recover-reset").addEventListener("click", async () => {
  const element = $("message-connexion");
  masquerMessage(element);
  try {
    await postJSON("/api/recover/reset", {
      username: $("recover-username").value.trim(),
      answer: $("recover-answer").value.trim(),
      newPassword: $("recover-new-password").value,
    });
    afficherMessage(element, "Mot de passe réinitialisé. Connecte-toi avec ta carte et le nouveau mot de passe.", "succes");
    if ($("recover-username").value.trim().toLowerCase() === "demo") {
      $("login-card").value = "4556 1234 5678 9010";
    }
    $("login-password").value = $("recover-new-password").value;
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  }
});

$("btn-logout").addEventListener("click", async () => {
  try { await postJSON("/api/logout", {}); } catch (_) { /* session locale quand même fermée */ }
  jeton = "";
  localStorage.removeItem("mini-banque-jeton");
  utilisateurConnecte = null;
  comptes = [];
  compteSelectionneId = null;
  $("ecran-principal").hidden = true;
  $("ecran-connexion").hidden = false;
  $("login-password").value = "";
  window.scrollTo({ top: 0 });
});

// ---------------------------------------------------------------------
// Opérations sur le compte sélectionné
// ---------------------------------------------------------------------

$("btn-deposit").addEventListener("click", (evenement) => {
  gererMontantEtOperation(
    evenement.currentTarget,
    "/api/deposit",
    (compte, montant) => ({ accountId: compte.id, amount: montant }),
    (compte, montant) =>
      `Déposer ${montant} ${compte.devise} dans « ${compte.nom} » ?\n` +
      `Solde actuel : ${formaterArgent(compte.soldeCents, compte.devise)}`
  );
});

$("btn-withdraw").addEventListener("click", (evenement) => {
  gererMontantEtOperation(
    evenement.currentTarget,
    "/api/withdraw",
    (compte, montant) => ({ accountId: compte.id, amount: montant }),
    (compte, montant) =>
      `Retirer ${montant} ${compte.devise} de « ${compte.nom} » ?\n` +
      `Solde actuel : ${formaterArgent(compte.soldeCents, compte.devise)}\n` +
      `Limite par opération : ${formaterArgent(compte.limiteDebitCents, compte.devise)}`
  );
});

$("btn-pay-bill").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  masquerMessage(element);
  const compte = compteSelectionne();
  if (!compte) { afficherMessage(element, "Choisis d'abord un compte."); return; }
  const payee = $("bill-payee").value.trim();
  if (!payee) { afficherMessage(element, "Entre le bénéficiaire de la facture, par exemple Hydro-Québec (fictif)."); $("bill-payee").focus(); return; }
  const montant = $("op-amount").value.trim();
  const erreurMontant = montantTexteValide(montant);
  if (erreurMontant) { afficherMessage(element, erreurMontant); $("op-amount").focus(); return; }
  if (!window.confirm(
    `Payer ${montant} ${compte.devise} à ${payee} depuis « ${compte.nom} » ?\n` +
    `Frais d'opération : ${formaterArgent(compte.fraisOperationCents, compte.devise)}\n` +
    `Solde actuel : ${formaterArgent(compte.soldeCents, compte.devise)}`
  )) return;
  bouton.disabled = true;
  try {
    const donnees = await postJSON("/api/pay-bill", {
      accountId: compte.id,
      amount: montant,
      payee,
      reference: $("bill-reference").value.trim(),
      dueDate: $("bill-due-date").value.trim(),
    });
    afficherMessage(element, donnees.message, "succes");
    rendreComptes(donnees.comptes, compte.id);
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

$("btn-transfer").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  masquerMessage(element);
  const source = compteSelectionne();
  if (!source) { afficherMessage(element, "Choisis d'abord le compte source en le touchant dans la liste."); return; }
  const destinationId = Number($("transfer-destination").value);
  const destination = comptes.find((c) => c.id === destinationId);
  if (!destination) { afficherMessage(element, "Choisis un compte de destination différent."); return; }
  const montant = $("op-amount").value.trim();
  const erreurMontant = montantTexteValide(montant);
  if (erreurMontant) { afficherMessage(element, erreurMontant); $("op-amount").focus(); return; }
  const conversion = source.devise !== destination.devise;
  if (!window.confirm(
    `${conversion ? "Convertir/transférer" : "Transférer"} ${montant} ${source.devise} ?\n` +
    `De : ${source.nom}\nVers : ${destination.nom} (${destination.devise})\n` +
    (conversion ? "Le montant reçu sera converti au taux fixe 1 USD = 1,36 CAD.\n" : "") +
    `Frais d'opération : ${formaterArgent(source.fraisOperationCents, source.devise)}\n` +
    `Solde source actuel : ${formaterArgent(source.soldeCents, source.devise)}`
  )) return;
  bouton.disabled = true;
  try {
    const donnees = await postJSON("/api/transfer", {
      sourceId: source.id,
      destinationId: destination.id,
      amount: montant,
    });
    afficherMessage(element, donnees.message, "succes");
    rendreComptes(donnees.comptes, source.id);
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

// ---------------------------------------------------------------------
// Ouverture de compte
// ---------------------------------------------------------------------

$("btn-open-account").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  masquerMessage(element);
  const depotTexte = $("new-account-deposit").value.trim();
  if (depotTexte && montantTexteValide(depotTexte)) {
    afficherMessage(element, montantTexteValide(depotTexte));
    $("new-account-deposit").focus();
    return;
  }
  bouton.disabled = true;
  try {
    const donnees = await postJSON("/api/accounts", {
      name: $("new-account-name").value.trim(),
      typeCompte: $("new-account-type").value,
      devise: $("new-account-currency").value,
      initialDeposit: depotTexte || "0",
    });
    afficherMessage(element, donnees.message, "succes");
    rendreComptes(donnees.comptes, donnees.compte?.id ?? null);
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

// ---------------------------------------------------------------------
// Prêt et conversion
// ---------------------------------------------------------------------

function parametresPretDepuisFormulaire() {
  const principal = $("loan-principal").value.trim();
  const erreurMontant = montantTexteValide(principal);
  if (erreurMontant) throw new Error(erreurMontant);
  const taux = $("loan-rate").value.trim();
  if (!taux || !Number.isFinite(Number(taux.replace(",", ".")))) {
    throw new Error("Taux annuel invalide. Entre un pourcentage, par exemple 6,5.");
  }
  const mois = Number.parseInt($("loan-months").value.trim(), 10);
  if (!Number.isInteger(mois) || mois < 6 || mois > 120) {
    throw new Error("Durée invalide : elle doit être entre 6 et 120 mois.");
  }
  return { principal, annualRatePercent: taux, months: mois };
}

function texteSimulation(s) {
  const lignes = [
    `Mensualité prévue : ${formaterArgent(s.mensualiteCents, "CAD")}`,
    `Intérêts totaux : ${formaterArgent(s.interetTotalCents, "CAD")}`,
    `Total des remboursements : ${formaterArgent(s.totalCents, "CAD")}`,
    "",
    "Premières échéances :",
  ];
  for (const e of s.echeancier.slice(0, 6)) {
    lignes.push(
      `Mois ${e.mois} — paiement ${formaterArgent(e.paiementCents, "CAD")} ` +
      `(intérêts ${formaterArgent(e.interetCents, "CAD")}, capital ${formaterArgent(e.capitalCents, "CAD")})`
    );
  }
  const derniere = s.echeancier[s.echeancier.length - 1];
  lignes.push("", `Dernière échéance (mois ${derniere.mois}) : ${formaterArgent(derniere.paiementCents, "CAD")}`);
  return lignes.join("\n");
}

$("btn-loan-calculate").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  masquerMessage(element);
  bouton.disabled = true;
  try {
    derniersParametresPret = parametresPretDepuisFormulaire();
    const donnees = await postJSON("/api/loan/calculate", derniersParametresPret);
    const zone = $("loan-result");
    zone.textContent = texteSimulation(donnees.simulation);
    zone.hidden = false;
    $("btn-loan-save").hidden = false;
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

$("btn-loan-save").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  if (!derniersParametresPret) {
    afficherMessage(element, "Calcule d'abord une simulation.");
    return;
  }
  bouton.disabled = true;
  try {
    await postJSON("/api/loan/save", derniersParametresPret);
    afficherMessage(element, "Simulation enregistrée. Aucun montant n'a été déposé au compte.", "succes");
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

$("btn-convert").addEventListener("click", async (evenement) => {
  const bouton = evenement.currentTarget;
  const element = $("message-principal");
  masquerMessage(element);
  const montant = $("convert-amount").value.trim();
  const erreurMontant = montantTexteValide(montant);
  if (erreurMontant) { afficherMessage(element, erreurMontant); $("convert-amount").focus(); return; }
  const [de, vers] = $("convert-direction").value.split("-");
  bouton.disabled = true;
  try {
    const donnees = await postJSON("/api/convert", { amount: montant, from: de, to: vers });
    const zone = $("convert-result");
    zone.textContent =
      `${formaterArgent(donnees.montantCents, donnees.from)} = ` +
      `${formaterArgent(donnees.convertiCents, donnees.to)} (${donnees.taux})`;
    zone.hidden = false;
  } catch (erreur) {
    afficherMessage(element, erreur.message);
  } finally { bouton.disabled = false; }
});

// restauration de session si un jeton existe déjà
restaurerSession();
