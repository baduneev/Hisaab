// Builds docs/manual/index.html from the captured screenshots and pins.json.
// Run: node docs/manual/build.mjs   (after capture.mjs)
import { readFileSync, writeFileSync } from 'node:fs';

const here = p => new URL(p, import.meta.url);
const pins = JSON.parse(readFileSync(here('./pins.json'), 'utf8'));

// A figure: screenshot + numbered pins + matching numbered steps.
// steps: [pinNumberFromCapture | null, html] in the order a person does them.
// Display numbers follow that order, so the pins on the picture read 1, 2, 3…
function fig(name, alt, steps = [], { caption = '', narrow = false, inside = [] } = {}) {
  const meta = pins[name];
  const marks = [];
  const items = steps.map(([pin, html], i) => {
    const n = i + 1;
    const spot = pin && meta.pins.find(p => p.n === pin);
    if (pin && !spot) throw new Error(`${name}: no pin ${pin}`);
    if (spot) marks.push(`<span class="pin${inside.includes(pin) ? ' in' : ''}" style="left:${spot.x}%;top:${spot.y}%">${n}</span>`);
    return `<li${spot ? '' : ' class="nopin"'}><span class="num" aria-hidden="true">${n}</span><div>${html}</div></li>`;
  }).join('');
  return `<figure class="shot${narrow ? ' narrow' : ''}">
  <div class="frame"><a href="img/${name}.jpg" class="zoom"><img src="img/${name}.jpg" width="${meta.w}" height="${meta.h}" alt="${alt} (opens full size)" loading="lazy" decoding="async"></a><span aria-hidden="true">${marks.join('')}</span></div>
  ${caption ? `<figcaption>${caption}</figcaption>` : ''}
</figure>
${items ? `<ol class="steps">${items}</ol>` : ''}`;
}

const b = s => `<b class="ui">${s}</b>`; // an on-screen label, exactly as the app writes it

const chapters = [
  ['start', 'Start here'],
  ['setup', 'Set up your business'],
  ['sell', 'Selling'],
  ['jobs', 'Quotations and jobs'],
  ['buy', 'Buying'],
  ['fix', 'Returns and mistakes'],
  ['stock', 'Stock'],
  ['money', 'Money and reports'],
  ['safe', 'Keep your books safe'],
  ['roles', 'Who can do what'],
  ['faq', 'Quick answers'],
];

const body = `
<section id="start">
<h2><span class="ch">1</span>Start here</h2>
<p>Hisaab keeps the books for a shop or small business in Nepal: what you sell, what you buy, who owes you, who you owe, and what is in stock. You don't need to know accounting. You record what happened (a sale, a payment, a delivery) and Hisaab does the bookkeeping behind it.</p>
<p class="howto">How to read this manual: each picture has numbered markers like <span class="pin inline">1</span>. The steps under the picture use the same numbers. Words in ${b('bold green')} are written exactly as they appear in the app. On a phone, tap a picture to see it full size.</p>

<h3 id="sign-in">Sign in</h3>
${fig('sign-in', 'The Hisaab sign-in form with email and password fields', [
  [1, `Type the email address your owner used when they added you.`],
  [2, `Type your password. The first time, use the password the owner gave you, then change it (see <a href="#account">My account</a>).`],
  [4, `Forgot it? Select ${b('Forgot password?')} and follow the email.`],
  [3, `Select ${b('Sign in')}.`],
], { narrow: true })}

<h3 id="overview">The Overview page</h3>
<p>Owners and accountants land on the Overview. It answers the morning questions: how much money do we have, who should we collect from, who do we have to pay, and what is running low. Sales staff start on Sales, and warehouse staff start on Inventory.</p>
${fig('overview', 'The Overview page with the menu on the left and money figures in the middle', [
  [1, `The menu. Everything in Hisaab is one click from here. The items you see depend on your role.`],
  [2, `Search for any customer, product or invoice number.`],
  [3, `Switch dates between ${b('AD')} and ${b('BS')}. Pick the one you think in; the books are the same either way.`],
  [4, `Switch the whole app into ${b('नेपाली')}.`],
  [5, `${b('Cash and bank')}: the money you actually have today.`],
  [6, `${b('Record receipt')}: a customer paid you.`],
  [7, `${b('New invoice')}: you sold something. This is the button you'll use most.`],
], { inside: [3, 4, 7] })}
${fig('overview-collect', 'Collect first list, supplier payments and reorder list', [
  [1, `${b('Collect first')} lists unpaid invoices, oldest first, with how many days late each one is. Phone these customers first.`],
  [2, `${b('Supplier payments')} shows what you owe soon.`],
  [3, `${b('Reorder soon')} shows products close to their reorder level.`],
])}

<h3 id="phone">On your phone</h3>
<p>Hisaab works in the phone's browser; there is nothing to install. The menu moves to a bar at the bottom: ${b('Overview')}, ${b('Sales')}, ${b('Purchases')}, ${b('Contacts')} and ${b('More')} for everything else. Forms are the same as on a computer, one field under another.</p>
<div class="phones">
  <figure><img src="img/phone-overview.jpg" width="390" height="844" alt="Hisaab Overview on a phone" loading="lazy"><figcaption>Overview on a phone</figcaption></figure>
  <figure><img src="img/phone-sale.jpg" width="390" height="844" alt="A new sales invoice on a phone, with the bottom menu bar" loading="lazy"><figcaption>A new invoice on a phone</figcaption></figure>
</div>
</section>

<section id="setup">
<h2><span class="ch">2</span>Set up your business</h2>
<p>The owner does this once, usually on the first day. It takes about half an hour if you have your product list ready. Open ${b('Settings')} at the bottom of the menu.</p>

<h3 id="company">Company details, VAT and accounting style</h3>
${fig('settings-company', 'Company settings with accounting style, company details, VAT and warehouses', [
  [3, `${b('Accounting style')}. Choose ${b('Simple')} (recommended) if you just want cash, QR payments, expenses and who owes what. Choose ${b('Advanced')} if your accountant needs journals, bank reconciliation, the trial balance and the balance sheet. You can switch later.`],
  [1, `${b('Company details')}: your business name, PAN and address. These print on every invoice.`],
  [2, `Tick ${b('Company is VAT registered')} only if you are registered for VAT. This adds the ${b('Add 13% VAT')} option to invoices.`],
  [4, `${b('Branches & warehouses')}: add each place you keep stock with ${b('Add warehouse')}. One shop with a back store can be one warehouse.`],
])}

<h3 id="team">Add your staff</h3>
<p>Give each person their own login, so the history shows who did what. Open ${b('Team & roles')}.</p>
${fig('settings-team', 'The Add member form on the Team & roles tab', [
  [1, `${b('Full name')} and ${b('Email address')} of the staff member.`],
  [2, `${b('Role')} decides what they can see and do. See <a href="#roles">Who can do what</a>.`],
  [3, `${b('Initial password')}: tell it to them in person. They should change it after signing in.`],
  [4, `Select ${b('Add member')}.`],
])}

<h3 id="contacts">Customers and suppliers</h3>
<p>Open ${b('Contacts')} and select ${b('Add contact')}. You can also skip this for one-off cash sales: invoices can go to ${b('Walk-in customer (no name)')}.</p>
${fig('contact-add', 'The Add contact form', [
  [1, `${b('Contact name')}: the shop or person, as you'd say it.`],
  [2, `${b('Contact type')}: customer, supplier, or both.`],
  [3, `${b('Credit days')}: how long they get to pay. 30 means an invoice is due 30 days after its date. Use 0 for cash-only customers.`],
  [4, `Select ${b('Save contact')}. PAN is optional.`],
], { narrow: true, inside: [4] })}
<p>Select any contact to see their statement: every invoice and payment, and what is still open.</p>
${fig('contact-statement', 'A customer statement with tabs for transactions, outstanding and ledger', [
  [3, `${b('Record payment')} when they pay you.`],
  [1, `${b('Customer statement')}: what they bought, what they paid and what they still owe.`],
  [2, `${b('Transactions')}, ${b('Ledger')} and ${b('Outstanding')} show the same account three ways. ${b('Outstanding')} is the one to send when you ask for money.`],
], { inside: [1, 2, 3] })}

<h3 id="products">Products</h3>
<p>Open ${b('Inventory')} and select ${b('Add product')}.</p>
${fig('product-add', 'The Add product form', [
  [1, `${b('Product name')}, the way it should print on the invoice.`],
  [5, `Tick ${b('Service or made-to-order')} for work you don't keep in stock (design, printing, repairs). Hisaab won't count stock for it.`],
  [2, `${b('SKU')} is your own short code. ${b('Category')} groups products in reports.`],
  [3, `${b('Sale price (NPR)')}. For items priced by quantity or size, choose ${b('By quantity')} or ${b('By size')} instead of ${b('One price')}.`],
  [4, `${b('Reorder level')}: when stock falls to this number, the product shows in ${b('Reorder soon')}.`],
  [null, `Scroll down and select ${b('Save product')}. If you sell in packs, set ${b('Base unit')} (for example bottle), ${b('Pack unit')} (carton) and ${b('Base units per pack')} (24).`],
], { narrow: true })}

<h3 id="import">Already have a list? Import it</h3>
<p>If your contacts, products or opening stock are already in a spreadsheet, don't type them one by one. Owners and accountants can open ${b('Settings')} → ${b('Data imports')}.</p>
${fig('settings-imports', 'The Data imports tab', [
  [1, `Choose the ${b('Import type')}: contacts, products, opening stock and so on.`],
  [2, `${b('Download template')}, open it in Excel and copy your list into it. Keep the column names as they are, and save it as CSV.`],
  [3, `Choose the file under ${b('CSV file')} (or paste the rows into ${b('CSV contents')}), then select ${b('Preview import')} and check what will be added. If any row has an error, nothing is imported, so fix the row and try again.`],
])}
</section>

<section id="sell">
<h2><span class="ch">3</span>Selling</h2>
<p>Every sale follows the same three steps: <strong>fill the invoice, save it as a draft, then post it</strong>. A draft is a note to yourself. It changes nothing in your books until you post it.</p>

<h3 id="invoice">Make an invoice</h3>
<p>Select ${b('New invoice')} on the Overview, or ${b('Sales')} → ${b('New invoice')}.</p>
${fig('sale-new', 'The top of a new sales invoice: customer, dates, job tracking and how the customer paid', [
  [1, `${b('Customer')}. Pick from your contacts, or leave ${b('Walk-in customer (no name)')} for a counter sale.`],
  [2, `${b('Transaction date (AD)')} is today unless you change it.`],
  [3, `${b('Due date (AD)')}: leave it blank and Hisaab uses the customer's credit days.`],
  [5, `Tick ${b('Track as a job (design, production, delivery)')} for work you'll make and deliver later. See <a href="#jobs">Quotations and jobs</a>.`],
  [4, `${b('Paid by')}: ${b('Cash')}, ${b('QR or cheque')}, or ${b('Not paid yet')}. If they paid now, Hisaab records the payment with the invoice, so you don't need a separate receipt.`],
])}

<h3 id="lines">Add products, discounts and VAT</h3>
${fig('sale-lines', 'The products section of an invoice with two lines, a line discount, a bill discount and VAT', [
  [1, `${b('Product')}: start typing the name and pick it from the list. The price fills in by itself.`],
  [2, `${b('Quantity')}.`],
  [3, `${b('Unit')}: piece, pack, bag, whatever you set up for that product.`],
  [4, `${b('Discount')} on one line. Use the small switch to give it as <strong>%</strong> or as <strong>Rs</strong>.`],
  [5, `${b('Add line')} for the next product.`],
  [6, `${b('Bill discount')}: a discount on the whole invoice, after the line discounts.`],
  [7, `${b('Add 13% VAT')} (VAT-registered companies only). Tick ${b('Prices include VAT')} if your prices already contain it. If you wrote a paper VAT bill, type its number in ${b('Physical VAT bill no.')}`],
  [8, `The totals. Check this matches what the customer expects to pay before you save.`],
])}
${fig('sale-save', 'The Notes box and Save draft button at the bottom of the invoice', [
  [null, `Add ${b('Notes')} if you want something printed on the invoice, like delivery instructions.`],
  [2, `Select ${b('Save draft')}.`],
], { inside: [2] })}
<p class="tip">Hisaab keeps what you've typed on this device while you work (${b('Draft saved on this device')}). If the page closes or the internet drops, open the form again and your entries are still there.</p>

<h3 id="post">Check it, then post it</h3>
${fig('sale-draft', 'A saved draft invoice with the Post transaction button', [
  [1, `${b('Draft transaction')}: read it once. Customer, quantities, prices, total.`],
  [3, `Something wrong? ${b('Edit draft')}.`],
  [2, `All good? ${b('Post transaction')}. The invoice gets its number, stock goes down, and the customer's balance goes up.`],
], { inside: [3] })}
<div class="warn"><strong>After posting, an invoice can't be edited or deleted.</strong> That is what makes the books trustworthy. If a posted invoice is wrong, make a return for it (see <a href="#fix">Returns and mistakes</a>) and issue a new one.</div>

<h3 id="print">Print or send the invoice</h3>
${fig('sale-posted', 'A posted invoice with print, PDF, payment and return actions', [
  [1, `${b('Download PDF')} to send it on Viber, WhatsApp or email.`],
  [2, `${b('Print (A4)')} for a paper copy.`],
  [3, `${b('Record payment')} when the customer pays later.`],
  [4, `${b('Create return')} if goods come back. See <a href="#return">Sales return</a>.`],
], { inside: [1, 2, 3, 4] })}

<h3 id="receipt">The customer pays</h3>
<p>Use ${b('Record payment')} on the invoice or the customer's statement, or ${b('Record receipt')} on the Overview.</p>
${fig('receipt-new', 'A new customer receipt matched to an invoice', [
  [1, `${b('Customer')}: who paid.`],
  [2, `${b('Amount (NPR)')}: how much they handed over.`],
  [3, `${b('Paid with')}: cash, or ${b('QR, bank or cheque')}.`],
  [4, `${b('Invoice to settle (optional)')}: the invoice this money is for.`],
  [5, `${b('Allocation amount')}: how much of the payment goes to that invoice. Anything left over stays as an advance in the customer's name and can be used on their next invoice.`],
  [null, `${b('Save draft')}, check it, then ${b('Post transaction')}, the same as an invoice.`],
])}
</section>

<section id="jobs">
<h2><span class="ch">4</span>Quotations and jobs</h2>
<p>For work that takes days (printing, tailoring, signboards, furniture), give the customer a quotation first, then track the job until pickup.</p>

<h3 id="quotation">Quotation, advance and invoice</h3>
<p>Make a quotation the same way as an invoice: ${b('Sales')} → ${b('Quotation')}. A quotation doesn't touch your books.</p>
${fig('quotation', 'A quotation with job status, advance payment and convert to invoice', [
  [4, `${b('Job ticket')} prints a sheet for the workshop with the job and its details, without prices.`],
  [2, `${b('Convert to invoice')} when the job is agreed or delivered. The lines are copied over; you only post it.`],
  [3, `${b('Record advance payment')} if the customer pays something up front. It is used on the invoice automatically when you post it.`],
  [1, `${b('Job status')} shows where the work is.`],
], { inside: [2, 3, 4] })}

<h3 id="board">The Jobs board</h3>
${fig('jobs', 'The Jobs board with columns for each stage of work', [
  [3, `${b('New job invoice')} starts a new job.`],
  [1, `Each column is a stage: ${b('Received')}, ${b('Designing')}, ${b('In production')}, ${b('Ready for pickup')}.`],
  [2, `${b('Move to …')} moves a job to the next stage. Call the customer when it reaches ${b('Ready for pickup')}.`],
  [null, `Delivered jobs drop off the board. Tick ${b('Show delivered jobs')} to see them again.`],
])}
</section>

<section id="buy">
<h2><span class="ch">5</span>Buying</h2>
<p>Buying has up to four records, one for each thing that happens in real life. Small shops often use only the last three.</p>
${fig('purchases', 'The Purchases page with the purchase record buttons', [
  [1, `${b('New purchase order')}: what you asked the supplier for. Optional, and it doesn't touch your books.`],
  [2, `${b('Goods receipt')}: the goods arrived. Stock goes up.`],
  [3, `${b('Supplier bill')}: the supplier's invoice. Now you owe them.`],
  [4, `${b('Supplier payment')}: you paid them.`],
], { inside: [2, 3, 4] })}
<p>${b('Purchase return')} is for goods you send back. See <a href="#refund">Refund the customer</a> for how refunds work.</p>

<h3 id="grn">Goods arrive</h3>
${fig('goods-receipt', 'A goods receipt with supplier, warehouse and product lines', [
  [1, `${b('Supplier')}: who delivered.`],
  [2, `${b('Warehouse')}: where you put the goods.`],
  [3, `${b('Product')}: what arrived, with the quantity you counted, not the quantity ordered.`],
  [4, `${b('Unit')}: for example carton, or single pieces.`],
  [5, `${b('Unit price')}: what you pay per unit. This is used to work out your profit.`],
])}

<h3 id="bill">Enter the supplier's bill</h3>
${fig('bill', 'A supplier bill form', [
  [1, `${b('Supplier')}.`],
  [3, `${b('Due date (AD)')}: when you have to pay. It shows on the Overview under ${b('Supplier payments')}.`],
  [2, `${b('Original document')}: the goods receipt this bill is for. The bill covers the whole delivery, so stock isn't counted twice.`],
])}
<p class="tip">Quicker: open the posted goods receipt and select ${b('Create supplier bill')}. The supplier, products and prices are filled in for you.</p>

<h3 id="pay">Pay the supplier</h3>
${fig('payment', 'A supplier payment form', [
  [1, `${b('Supplier')}: who you paid.`],
  [2, `${b('Amount (NPR)')}.`],
  [3, `${b('Paid from')}: cash or your bank or QR account.`],
  [4, `${b('Invoice to settle (optional)')}: which of their bills this pays.`],
])}
</section>

<section id="fix">
<h2><span class="ch">6</span>Returns and mistakes</h2>
<p>Posted records are never changed or deleted. Instead, you add a record that undoes them. Both stay in the history, so anyone can see what happened and when.</p>

<h3 id="return">Sales return</h3>
<p>On the posted invoice, select ${b('Create return')}, choose the items and quantities that came back, add a reason, then save and post. Stock goes back up, and the customer owes less.</p>
${fig('return', 'A posted sales return with a refund button', [
  [1, `${b('View original')} opens the invoice this return belongs to.`],
  [2, `If the customer already paid, select ${b('Refund customer')} to give the money back.`],
], { inside: [2] })}

<h3 id="refund">Refund the customer</h3>
${fig('refund', 'The refund form for a sales return', [
  [1, `${b('Refund to customer')}: Hisaab fills in the customer and the return for you.`],
  [2, `${b('Amount (NPR)')}: you can't refund more than the return is worth.`],
  [3, `${b('Paid from')}: the cash drawer or the account the money leaves from.`],
])}
<p>Goods going back to a supplier work the same way: open the goods receipt, select ${b('Create return')}, then ${b('Record supplier refund')} when they pay you back. Only owners and accountants can record refunds.</p>

<h3 id="reverse">Undo a payment entered by mistake</h3>
${fig('reverse', 'A posted receipt with the Reverse payment button', [
  [1, `Open the receipt or payment and select ${b('Reverse payment')}. Use this when a cheque bounced or the payment was entered by mistake. After you confirm, the money comes off your cash or bank balance today, and any invoice it paid becomes due again. Only owners and accountants see this button.`],
  [2, `If the payment is right but wasn't matched to an invoice (it is sitting as an advance), don't reverse it. Use ${b('Allocate an advance')} to set it against the invoice it was meant for.`],
])}
<div class="warn"><strong>Wrong invoice?</strong> Make a full return for it, then a new, correct invoice. Never post a second invoice "to cancel" the first one.</div>
</section>

<section id="stock">
<h2><span class="ch">7</span>Stock</h2>
<p>Stock changes by itself when you post sales, goods receipts and returns. Use ${b('Inventory')} for everything else.</p>
${fig('inventory', 'The Inventory page with stock actions and product list', [
  [1, `${b('Receive stock')}: goods arrived (the same as a goods receipt).`],
  [3, `${b('Transfer stock')}: move goods from one warehouse to another.`],
  [2, `${b('Adjust stock')}: after a count, when the shelf doesn't match the screen. Breakage, expiry and lost goods go here too, with a reason.`],
  [4, `Tick ${b('Low stock only')} to see what needs reordering.`],
  [null, `Starting out with goods already on the shelf? Use ${b('Opening stock')} once, with what you counted on day one.`],
], { inside: [1, 2, 3, 4] })}
</section>

<section id="money">
<h2><span class="ch">8</span>Money and reports</h2>

<h3 id="accounting">Money in and out</h3>
${fig('accounting', 'The Accounting page in Simple style with money tiles and a list of payments', [
  [3, `${b('Record expense')} for rent, electricity, salaries, tea for the shop, anything you pay that isn't stock.`],
  [1, `How much is in cash and in the bank or QR account right now.`],
  [2, `Filter the list: ${b('All')}, ${b('Cash')} or ${b('QR & cheque')}. Use ${b('Cash')} at closing time to check the drawer.`],
], { inside: [3, 2] })}
${fig('expense', 'The expense form', [
  [1, `${b('Amount (NPR)')}.`],
  [2, `${b('Paid from')}: cash or bank.`],
  [3, `${b('Expense category')}: ${b('Operating expenses')}, ${b('Rent and utilities')} or ${b('Transport and delivery')}, so the profit report shows where money goes.`],
])}

<h3 id="reports">Reports</h3>
${fig('reports', 'The Reports page with the report list and date range', [
  [null, `Pick a report from the list on the left. The ones most owners use:<ul>
    <li>${b('Profit & loss')}: what you earned minus what it cost you. <em>Profit isn't the same as cash</em>: a sale on credit is profit today but cash only when the customer pays.</li>
    <li>${b('Cash flow')}: where the cash actually came from and went.</li>
    <li>${b('Receivables aging')}: who owes you, grouped by how late they are.</li>
    <li>${b('Payables aging')}: who you owe.</li>
    <li>${b('Inventory valuation')} and ${b('Product margins')}: what your stock is worth and what you earn on each product.</li></ul>`],
  [2, `${b('From (AD)')} and ${b('To (AD)')}: the period. The fiscal year runs from 1 Shrawan to the end of Asar.`],
  [4, `${b('Print')} for a paper copy.`],
  [3, `${b('Export CSV')} to open it in Excel or send it to your accountant.`],
], { inside: [3, 4] })}

<h3 id="insights">Ask a question</h3>
<p>${b('Insights')} answers questions about your own books in plain words. It only appears if it is turned on for your company.</p>
${fig('insights', 'The Insights page with a question box and suggested questions', [
  [1, `Type ${b('Your business question')}, for example "Which product made the most profit last month?"`],
  [2, `Or select one of the suggested questions.`],
  [3, `${b('Signals worth your attention')}: things Hisaab noticed, such as a customer who has stopped paying on time.`],
])}
<p class="tip">Treat the answers as a starting point. The reports are the official figures.</p>
</section>

<section id="safe">
<h2><span class="ch">9</span>Keep your books safe</h2>

<h3 id="backup">Back up to Excel</h3>
<p>Select ${b('Excel backup')} on the Overview.</p>
${fig('backup', 'The Excel backup window', [
  [1, `${b('Download Excel file')} saves everything (contacts, products, transactions) into one file. Do this at least once a week and keep the file somewhere other than the shop computer.`],
  [2, `${b('Keep a file on this computer updated')}: choose a file once, and Hisaab refreshes it every hour or every 24 hours while the app is open. This needs a browser that allows it, such as Chrome or Edge on a computer.`],
], { narrow: true })}

<h3 id="lock">Close a month or year</h3>
<p>When your accountant has checked a period, lock it, so nobody can post anything dated inside it by accident. ${b('Settings')} → ${b('Fiscal periods')}.</p>
${fig('periods', 'The Fiscal periods tab with the lock date', [
  [1, `${b('Lock through (AD)')}: the last day to lock, for example the last day of Asar.`],
  [2, `Tick the box to confirm you reviewed the reports for that period.`],
  [3, `Select ${b('Lock period')}. A lock can't be undone in the app, so check the date twice.`],
])}

<h3 id="account">My account: password, language and look</h3>
${fig('account', 'The My account tab with appearance, language and password', [
  [3, `${b('Appearance')}: ${b('Light')}, ${b('Dark')}, or ${b('Match device')}.`],
  [2, `${b('Language')}: ${b('English')} or ${b('नेपाली')}. This only changes your own screen.`],
  [1, `${b('Change your password')}. Do this after your first sign-in, and whenever someone leaves the business.`],
])}
<p>Owners can see who changed what in ${b('Settings')} → ${b('Audit history')}.</p>
</section>

<section id="roles">
<h2><span class="ch">10</span>Who can do what</h2>
<p>Each staff member has one role. Pick the smallest role that lets them do their job.</p>
<div class="table-wrap" tabindex="0" role="region" aria-label="Roles and what they can do">
<table>
<thead><tr><th scope="col">Role</th><th scope="col">Can do</th><th scope="col">Typical person</th></tr></thead>
<tbody>
<tr><th scope="row">Owner</th><td>Everything, including company settings, staff, imports, locking periods and the audit history.</td><td>The business owner</td></tr>
<tr><th scope="row">Accountant</th><td>All sales, buying, money and reports. Imports, fiscal periods and audit history. Refunds and reversing payments. Not company settings or staff.</td><td>Your accountant or bookkeeper</td></tr>
<tr><th scope="row">Sales</th><td>Invoices, quotations, receipts from customers and sales returns.</td><td>Counter staff</td></tr>
<tr><th scope="row">Warehouse</th><td>Goods receipts, stock transfers, stock adjustments and purchase returns.</td><td>Store keeper</td></tr>
<tr><th scope="row">Viewer</th><td>Can look at everything, including costs and reports, but can't record anything.</td><td>A partner or an auditor</td></tr>
</tbody></table></div>
</section>

<section id="faq">
<h2><span class="ch">11</span>Quick answers</h2>
<dl class="faq">
<dt>A bar at the top says "You are offline".</dt>
<dd>The internet dropped. Keep typing: drafts are kept on this device. You can post once the connection is back. Figures on screen may be a few minutes old until then.</dd>
<dt>I was sent back to the sign-in page.</dt>
<dd>For safety, Hisaab signs you out after a while. Sign in again. Anything you were typing in a form is still saved on the device.</dd>
<dt>I can't find a button that's in this manual.</dt>
<dd>Your role probably doesn't include it (see <a href="#roles">Who can do what</a>), or your company uses the ${b('Simple')} accounting style. Ask the owner.</dd>
<dt>The invoice total looks wrong.</dt>
<dd>Check, in this order: the unit (pack or piece), line discounts set to % instead of Rs, the bill discount, and whether ${b('Prices include VAT')} should be ticked.</dd>
<dt>Hisaab won't let me post.</dt>
<dd>The message on screen says why and what to change. Common reasons: the date is inside a locked period, there isn't enough stock in that warehouse, or a required field is empty.</dd>
<dt>Can I delete a posted invoice?</dt>
<dd>No. Make a return for it. See <a href="#fix">Returns and mistakes</a>.</dd>
<dt>Where are my dates in Bikram Sambat?</dt>
<dd>Select ${b('AD')} in the top bar to switch to ${b('BS')}. Invoice numbers already use the Nepali fiscal year, for example INV-2083/84-00024.</dd>
</dl>
</section>`;

const toc = chapters.map(([id, t], i) => `<li><a href="#${id}"><span>${i + 1}</span>${t}</a></li>`).join('');

const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Hisaab user manual</title>
<meta name="claude:search" content="Hisaab user manual: how to sign in, set up a company, make invoices with discounts and VAT, record payments, quotations and jobs, purchases, returns and refunds, stock, reports, backups and staff roles.">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
@font-face { font-family: 'Jakarta'; src: url('fonts/jakarta.woff2') format('woff2'); font-weight: 200 800; font-display: swap; }
/* Colours are the app's own tokens, so the manual looks like the thing it explains. */
:root {
  color-scheme: light dark;
  --paper: light-dark(#ecf4e8, #0f2419);
  --card: light-dark(#ffffff, #163a2b);
  --ink: light-dark(#163a2b, #e8f3e1);
  --muted: light-dark(#4d665a, #b9cfc0);
  --rule: light-dark(#cbdac5, #2d4e3f);
  --link: light-dark(#1f6b45, #c3ef4d);
  --lime: #c3ef4d;
  --pin-ink: #163a2b;
  --warn-bg: light-dark(#fbf1d3, #3a2f10);
  --warn-ink: light-dark(#5e4100, #f6dc9a);
  --tip-bg: light-dark(#f1fbd6, #1d4a33);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; scroll-padding-top: 16px; }
@media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto; } }
body { margin: 0; background: var(--paper); color: var(--ink); font: 400 1.0625rem/1.6 'Jakarta', 'Plus Jakarta Sans', 'Segoe UI', sans-serif; }
a { color: var(--link); text-underline-offset: 3px; }
a:focus-visible, .table-wrap:focus-visible { outline: 3px solid var(--link); outline-offset: 3px; border-radius: 4px; }
.layout { display: grid; grid-template-columns: minmax(0, 1fr); max-width: 1180px; margin: 0 auto; padding: 0 20px 80px; }
header.cover { padding: 48px 0 28px; border-bottom: 2px solid var(--ink); margin-bottom: 8px; }
.cover .brand { display: flex; align-items: center; gap: 12px; font-weight: 800; font-size: 1.25rem; letter-spacing: -0.03em; }
.cover .brand img { flex: none; }
.cover h1 { font-size: clamp(2.1rem, 6vw, 3.4rem); line-height: 1.05; letter-spacing: -0.04em; margin: 22px 0 12px; font-weight: 750; }
.cover p { max-width: 62ch; margin: 0; color: var(--muted); font-size: 1.125rem; }
nav.toc { padding: 20px 0; }
nav.toc h2 { font-size: 0.95rem; margin: 0 0 8px; }
nav.toc ol { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 2px 18px; }
nav.toc a { display: flex; gap: 10px; align-items: baseline; padding: 8px 0; min-height: 44px; text-decoration: none; color: var(--ink); font-weight: 550; }
nav.toc a:hover { color: var(--link); }
nav.toc a span { font-variant-numeric: tabular-nums; color: var(--muted); font-weight: 500; min-width: 1.4em; }
main { min-width: 0; }
section { padding-top: 28px; }
section + section { border-top: 1px solid var(--rule); margin-top: 40px; }
h2 { display: flex; align-items: center; gap: 14px; font-size: clamp(1.6rem, 4vw, 2.1rem); line-height: 1.15; letter-spacing: -0.03em; margin: 0 0 14px; font-weight: 750; }
h2 .ch { display: inline-grid; place-items: center; flex: none; width: 1.6em; height: 1.6em; border-radius: 8px; background: var(--ink); color: var(--paper); font-size: 0.8em; }
h3 { font-size: 1.3rem; letter-spacing: -0.02em; margin: 40px 0 10px; font-weight: 700; }
p, .steps, dl, .warn, .tip { max-width: 70ch; }
b.ui { font-weight: 650; color: var(--link); }
.howto { background: var(--card); border: 1px solid var(--rule); border-radius: 10px; padding: 14px 16px; }

/* Signature: real screenshots with numbered pins that match the steps. */
figure { margin: 18px 0 0; }
.shot.narrow { max-width: 640px; }
.frame { position: relative; border: 1px solid var(--rule); border-radius: 10px; background: #ecf4e8; padding: 0; overflow: visible; box-shadow: 0 1px 0 var(--rule); }
.zoom { display: block; border-radius: 9px; }
.frame img { display: block; width: 100%; height: auto; border-radius: 9px; }
.pin { position: absolute; transform: translate(-88%, -50%); display: grid; place-items: center; width: 30px; height: 30px; border-radius: 50%; background: var(--lime); color: var(--pin-ink); border: 2.5px solid var(--pin-ink); font: 750 0.95rem/1 'Jakarta', sans-serif; box-shadow: 0 2px 6px #0f2a1e55; }
.pin.in { transform: translate(-20%, -50%); }
.pin.inline { position: static; transform: none; display: inline-grid; width: 24px; height: 24px; font-size: 0.8rem; vertical-align: text-bottom; box-shadow: none; margin: 0 2px; }
figcaption { font-size: 0.9rem; color: var(--muted); margin-top: 6px; }
.steps { list-style: none; padding: 0; margin: 16px 0 0; display: grid; gap: 12px; }
.steps > li { display: grid; grid-template-columns: 30px 1fr; gap: 12px; align-items: start; }
.steps .num { display: grid; place-items: center; width: 28px; height: 28px; border-radius: 50%; background: var(--lime); color: var(--pin-ink); border: 2px solid var(--pin-ink); font-weight: 750; font-size: 0.9rem; }
.steps > li.nopin .num { background: transparent; color: var(--ink); border: 2px dashed var(--muted); }
.steps ul { margin: 6px 0 0; padding-left: 1.1em; display: grid; gap: 4px; }
.phones { display: grid; grid-template-columns: repeat(2, minmax(0, 260px)); gap: 20px; }
.phones img { width: 100%; height: auto; border: 1px solid var(--rule); border-radius: 18px; display: block; }
.warn, .tip { border-radius: 10px; padding: 14px 16px; margin: 22px 0 0; }
.warn { background: var(--warn-bg); color: var(--warn-ink); border-left: 5px solid #8f6200; }
.tip { background: var(--tip-bg); border-left: 5px solid var(--link); }
.table-wrap { overflow-x: auto; border: 1px solid var(--rule); border-radius: 10px; background: var(--card); max-width: 900px; }
table { border-collapse: collapse; width: 100%; min-width: 560px; font-size: 0.98rem; }
th, td { text-align: left; vertical-align: top; padding: 12px 14px; border-bottom: 1px solid var(--rule); }
tbody tr:last-child > * { border-bottom: 0; }
thead th { font-size: 0.85rem; color: var(--muted); font-weight: 650; }
tbody th { font-weight: 700; white-space: nowrap; }
.faq dt { font-weight: 700; margin-top: 18px; }
.faq dd { margin: 4px 0 0; }
footer.end { margin-top: 56px; padding-top: 16px; border-top: 2px solid var(--ink); color: var(--muted); font-size: 0.92rem; }

@media (min-width: 1100px) {
  .layout { grid-template-columns: 230px minmax(0, 1fr); column-gap: 56px; }
  header.cover { grid-column: 1 / -1; }
  nav.toc { position: sticky; top: 0; align-self: start; max-height: 100vh; overflow-y: auto; padding-top: 34px; }
  nav.toc ol { grid-template-columns: 1fr; }
  nav.toc a { min-height: 0; padding: 6px 0; }
}
@media (max-width: 600px) {
  body { font-size: 1rem; }
  .layout { padding: 0 14px 60px; }
  .pin { width: 22px; height: 22px; font-size: 0.75rem; border-width: 2px; }
  .phones { gap: 12px; }
}
@media print {
  :root { color-scheme: light; }
  body { background: #fff; font-size: 10.5pt; }
  .layout { display: block; max-width: none; padding: 0; }
  nav.toc { break-after: page; }
  section { break-before: page; padding-top: 0; border-top: 0 !important; margin-top: 0 !important; }
  h3 { break-after: avoid; }
  figure, .steps > li, .warn, .tip, tr { break-inside: avoid; }
  .frame { box-shadow: none; width: fit-content; max-width: 100%; }
  .frame img { width: auto; max-width: 100%; max-height: 200mm; }
  .shot.narrow .frame img { max-height: 150mm; }
  .steps { margin-top: 10px; gap: 8px; }
  h3 { margin-top: 26px; }
  .pin { box-shadow: none; }
  .phones img { max-height: 115mm; width: auto; }
  a { color: #1f6b45; text-decoration: none; }
}
</style>
</head>
<body>
<div class="layout">
<header class="cover">
  <div class="brand"><img src="img/hisaab.svg" width="34" height="34" alt="">Hisaab</div>
  <h1>How to use Hisaab</h1>
  <p>A step-by-step guide for owners and staff. Each screen is shown as it looks in the app, with numbered markers that match the steps underneath.</p>
</header>
<nav class="toc" aria-label="Contents"><h2>Contents</h2><ol>${toc}</ol></nav>
<main>
${body}
<footer class="end">Pictures show the app as of December 2026. The names and amounts in them are sample data, not a real business.</footer>
</main>
</div>
</body>
</html>
`;

writeFileSync(here('./index.html'), html);
console.log('Wrote index.html', (html.length / 1024).toFixed(0) + ' KB');
