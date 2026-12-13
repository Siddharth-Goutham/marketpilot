const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function safeGet(key, fallback = '') {
    try {
        return localStorage.getItem(key) ?? fallback;
    } catch {
        return fallback;
    }
}

function safeSet(key, value) {
    try {
        localStorage.setItem(key, value);
    } catch { }
}

function numericPrice(value) {
    return Number(String(value || '').replace(/[^\d.]/g, '')) || 0;
}

function money(value) {
    return `₹${Number(value).toLocaleString('en-IN', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    })}`;
}

function displayDate() {
    const el = $('#todayDate');

    if (el) {
        el.textContent = new Intl.DateTimeFormat('en-IN', {
            weekday: 'long',
            day: 'numeric',
            month: 'long',
            year: 'numeric'
        }).format(new Date()).toUpperCase();
    }
}

/* Enforce Light Theme */
document.documentElement.dataset.theme = 'light';

/* Toast Notifications */
function showToast(title, message, options = {}) {
    const toast = $('#toast');

    if (!toast) return;

    const titleEl = $('#toastTitle');
    const textEl = $('#toastText');

    titleEl.textContent = title;
    textEl.textContent = message;

    if (options.linkHref && options.linkText) {
        textEl.appendChild(document.createTextNode(' '));
        const link = document.createElement('a');
        link.className = 'text-button';
        link.href = options.linkHref;
        link.textContent = options.linkText;
        textEl.appendChild(link);
    }

    toast.classList.add('show');

    clearTimeout(showToast.timer);

    showToast.timer = setTimeout(() => {
        toast.classList.remove('show');
    }, options.duration || 3600);
}

/* Page Initializers */
function initOverview() {
    displayDate();
}

function initWatchlist() {
    $('#stockSearch')?.addEventListener('input', e => {
        const term = e.target.value.toLowerCase();

        $$('.full-stock-row').forEach(row => {
            row.hidden = !row.textContent.toLowerCase().includes(term);
        });
    });

    $('#addStockButton')?.addEventListener('click', () => {
        $('#addModal')?.showModal();
    });
}

function initPricing() {
    const activePlan = document.body.dataset.currentPlan || 'Nidhi';

    const syncPlanButtons = (selectedPlan) => {
        $$('[data-plan]').forEach(btn => {
            const tier = btn.dataset.plan;
            if (tier === selectedPlan) {
                btn.textContent = `Current: ${tier}`;
                btn.classList.add('selected-plan');
            } else {
                btn.classList.remove('selected-plan');
                btn.textContent = `Choose ${tier}`;
            }
        });
    };

    syncPlanButtons(activePlan);

    $$('[data-plan]').forEach(button => {
        button.addEventListener('click', async () => {
            const plan = button.dataset.plan;
            const currentPlan = document.body.dataset.currentPlan || 'Nidhi';
            const endDate = document.body.dataset.endDate;

            if (plan === 'Nidhi') {
                if (currentPlan === 'Nidhi') {
                    showToast('Currently Nidhi', 'You are currently on the Nidhi free plan.');
                } else {
                    const expiryNote = endDate ? ` until ${endDate}` : ' for 1 month';
                    showToast(
                        `${currentPlan} Active`,
                        `Your ${currentPlan} plan is active${expiryNote}. It will automatically revert to Nidhi after 1 month.`
                    );
                }
                return;
            }

            if (plan === currentPlan) {
                showToast(`${plan} Active`, `You are already subscribed to ${plan}${endDate ? ` until ${endDate}` : ''}.`);
                return;
            }

            if (typeof Razorpay === 'undefined') {
                showToast('Gateway unavailable', 'Razorpay checkout script failed to load.');
                return;
            }

            const originalText = button.textContent;
            button.disabled = true;
            button.textContent = 'Opening checkout...';

            try {
                const res = await fetch('/create-subscription', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ plan })
                });
                const orderData = await res.json();
                if (!res.ok) throw new Error(orderData.error || 'Could not start checkout');

                const options = {
                    key: orderData.key_id,
                    amount: orderData.amount,
                    currency: orderData.currency,
                    name: 'MarketPilot',
                    description: `${plan} Monthly Subscription`,
                    order_id: orderData.order_id,
                    prefill: {
                        name: orderData.user_name,
                        email: orderData.user_email
                    },
                    theme: { color: '#065F46' },
                    handler: async function (response) {
                        const verifyRes = await fetch('/verify-subscription', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                plan,
                                razorpay_order_id: response.razorpay_order_id,
                                razorpay_payment_id: response.razorpay_payment_id,
                                razorpay_signature: response.razorpay_signature
                            })
                        });

                        const verifyData = await verifyRes.json();
                        if (!verifyRes.ok) {
                            showToast('Verification failed', verifyData.error || 'Signature mismatch');
                            return;
                        }

                        safeSet('marketpilot-plan', plan);
                        document.body.dataset.currentPlan = plan;
                        if (verifyData.end_date) {
                            document.body.dataset.endDate = verifyData.end_date;
                        }
                        syncPlanButtons(plan);
                        showToast(
                            `${plan} activated`,
                            `Active until ${verifyData.end_date}. Automatically reverts to Nidhi after 1 month.`
                        );
                    }
                };

                const rzp = new Razorpay(options);
                rzp.on('payment.failed', function (resp) {
                    showToast('Payment failed', resp.error?.description || 'Transaction declined.');
                });
                rzp.open();
            } catch (err) {
                showToast('Checkout error', err.message);
            } finally {
                button.disabled = false;
                if (!button.classList.contains('selected-plan')) {
                    button.textContent = originalText;
                }
            }
        });
    });
}

function initAuth() {
    const tabs = $$('.auth-tabs [data-auth-mode]');

    tabs.forEach(tab => {
        tab.addEventListener('click', () => {
            const signup = tab.dataset.authMode === 'signup';

            tabs.forEach(t => {
                t.classList.toggle('selected', t === tab);
            });

            if ($('#loginForm')) {
                $('#loginForm').hidden = signup;
            }

            if ($('#signupForm')) {
                $('#signupForm').hidden = !signup;
            }

            if ($('#authTitle')) {
                $('#authTitle').textContent = signup
                    ? 'Create your account'
                    : 'Welcome back';
            }

            if ($('#authSubtitle')) {
                $('#authSubtitle').textContent = signup
                    ? 'Start with a personal MarketPilot workspace.'
                    : 'Sign in to your MarketPilot workspace.';
            }
        });
    });

    ['loginForm', 'signupForm'].forEach(formId => {
        const form = $(`#${formId}`);
        if (!form) return;

        form.addEventListener('submit', () => {
            const btn = form.querySelector('.auth-submit');
            if (!btn) return;

            btn.textContent = formId === 'signupForm'
                ? 'Creating account...'
                : 'Signing in...';

            // Defer disabling by 1 tick so the browser still sends name="action" in POST data
            setTimeout(() => {
                btn.disabled = true;
            }, 0);
        });
    });
}

/* Global Event Listeners */
document.addEventListener('click', e => {
    const close = e.target.closest('[data-close]');
    if (close) {
        $(`#${close.dataset.close}`)?.close();
        return;
    }

    const predict = e.target.closest('[data-predict]');
    if (predict) {
        const symbol = predict.dataset.predict;
        const row = predict.closest('.full-stock-row');
        const resultBox = row?.querySelector('.prediction-result');

        predict.disabled = true;
        predict.textContent = 'Running...';

        fetch(`/watchlist/predict/${encodeURIComponent(symbol)}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        })
            .then(async res => {
                const data = await res.json();
                if (res.status === 403 || data.upgrade_required) {
                    const err = new Error(data.error || 'Model estimates are available exclusively on the Lakshmi plan.');
                    err.upgradeRequired = true;
                    throw err;
                }
                if (!res.ok || data.error) {
                    throw new Error(data.error || `Server error (${res.status})`);
                }
                return data;
            })
            .then(data => {
                if (resultBox) {
                    resultBox.querySelector('.pred-high').textContent = money(data.predicted_high);
                    resultBox.querySelector('.pred-low').textContent = money(data.predicted_low);
                    resultBox.removeAttribute('hidden');
                }

                predict.textContent = 'Refresh';
                const horizonLabel = String(data.prediction_for || '')
                    .replace(/_/g, ' ')
                    .toLowerCase()
                    .replace(/\b\w/g, c => c.toUpperCase());

                showToast(
                    `${symbol} (${horizonLabel})`,
                    `H: ${money(data.predicted_high)} · L: ${money(data.predicted_low)}`
                );
            })
            .catch(err => {
                if (err.upgradeRequired) {
                    showToast(
                        'Lakshmi plan required',
                        err.message,
                        { linkHref: '/pricing', linkText: 'Upgrade to Lakshmi →', duration: 6000 }
                    );
                } else {
                    showToast('Prediction failed', err.message);
                }
                predict.textContent = 'Predict';
            })
            .finally(() => {
                predict.disabled = false;
            });

        return;
    }
});

/* Sidebar */
$('#menuToggle')?.addEventListener('click', () => {
    $('#sidebar')?.classList.toggle('open');
});

/* Toast Close */
$('#toastClose')?.addEventListener('click', () => {
    $('#toast')?.classList.remove('show');
});

/* Page Initialization */
const page = document.body.dataset.page;

if (page === 'overview') initOverview();
if (page === 'watchlist') initWatchlist();
if (page === 'pricing') initPricing();
if (page === 'auth') initAuth();

/* NSE Symbol Autocomplete */
let nseSymbolsCache = null;

async function loadNseSymbols() {
    if (nseSymbolsCache) return nseSymbolsCache;
    try {
        const res = await fetch("/static/data/nse_symbols.json");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        nseSymbolsCache = await res.json();
    } catch (err) {
        console.error("Failed to load NSE symbols:", err);
        nseSymbolsCache = [];
    }
    return nseSymbolsCache;
}

document.addEventListener("DOMContentLoaded", () => {
    const input = document.getElementById("newSymbol");
    const fullNameInput = document.getElementById("selectedFullName");
    const dropdown = document.getElementById("symbol-suggestions");
    if (!input || !dropdown) return;

    // Preload JSON when user clicks into the input
    input.addEventListener("focus", loadNseSymbols);

    input.addEventListener("input", async () => {
        if (fullNameInput) fullNameInput.value = "";

        const query = input.value.trim().toUpperCase();
        if (!query) {
            dropdown.hidden = true;
            dropdown.innerHTML = "";
            return;
        }

        const symbols = await loadNseSymbols();

        // Show exact ticker prefix matches first, then company name matches
        const prefixMatches = symbols.filter((s) => s.symbol.startsWith(query));
        const nameMatches = symbols.filter(
            (s) => !s.symbol.startsWith(query) && s.name.toUpperCase().includes(query)
        );
        const matches = [...prefixMatches, ...nameMatches].slice(0, 7);

        if (!matches.length) {
            dropdown.hidden = true;
            return;
        }

        dropdown.innerHTML = matches
            .map(
                (item) => `
                <li data-symbol="${item.symbol}" data-name="${item.name}">
                    <strong>${item.symbol}</strong>
                    <span>${item.name}</span>
                </li>`
            )
            .join("");
        dropdown.hidden = false;
    });

    dropdown.addEventListener("click", (e) => {
        const li = e.target.closest("li[data-symbol]");
        if (!li) return;

        input.value = li.dataset.symbol;
        if (fullNameInput) {
            fullNameInput.value = li.dataset.name || "";
        }
        dropdown.hidden = true;
    });

    document.addEventListener("click", (e) => {
        if (!e.target.closest(".symbol-autocomplete-wrapper")) {
            dropdown.hidden = true;
        }
    });
});