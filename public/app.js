'use strict';
const $ = selector => document.querySelector(selector);
const money = cents => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(cents / 100);
const date = seconds => new Date(seconds * 1000).toLocaleString('vi-VN');
const state = { config: null, user: null, filter: 'all', register: false, offer: null, requestKey: null, requestBody: null };
let toastTimer;
function notify(message) {
  $('#toast').textContent = message;
  $('#toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $('#toast').hidden = true; }, 5000);
}
async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok || result.error) throw new Error(result.error || 'Không thể kết nối máy chủ.');
  return result;
}
function textNode(tag, content, className) {
  const element = document.createElement(tag);
  element.textContent = content;
  if (className) element.className = className;
  return element;
}
function showTab(tab) {
  if (tab === 'admin' && !state.user?.admin) return;
  document.querySelectorAll('.tab-panel').forEach(panel => { panel.hidden = panel.id !== tab; });
  document.querySelectorAll('.nav-button').forEach(button => button.classList.toggle('active', button.dataset.tab === tab));
  if (tab === 'admin') loadAdmin();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
async function refreshUser() {
  state.user = await api('/api/me');
  renderUser();
}
function renderUser() {
  const user = state.user;
  $('#account-name').textContent = user?.name || '';
  $('#auth-button').hidden = !!user;
  $('#logout').hidden = !user;
  $('#admin-nav').hidden = !user?.admin;
  $('#balance').textContent = money(user?.balance || 0);
  $('#wallet-balance').textContent = money(user?.balance || 0);
  $('#completed').textContent = user?.claims.length || 0;
  $('#wallet-mode').textContent = state.config.mode === 'demo' ? 'Số dư thử nghiệm · chỉ dùng để trải nghiệm' : 'Tích hợp doanh thu thật đang chờ hoàn tất';
  $('#ledger').replaceChildren();
  for (const entry of user?.ledger || []) {
    const row = textNode('div', '', 'list-row');
    const content = document.createElement('div');
    content.append(textNode('strong', entry.title), textNode('p', date(entry.created)));
    row.append(content, textNode('strong', `${entry.cents > 0 ? '+' : ''}${money(entry.cents)}`, entry.cents > 0 ? 'positive' : ''));
    $('#ledger').append(row);
  }
  $('#withdrawals').replaceChildren();
  for (const withdrawal of user?.withdrawals || []) $('#withdrawals').append(withdrawalRow(withdrawal));
  renderOffers();
}
const statusLabels = { pending: 'Chờ xử lý', paid: 'Đã xử lý mô phỏng', rejected: 'Đã hoàn tiền' };
function withdrawalRow(withdrawal) {
  const row = textNode('div', '', 'list-row');
  const content = document.createElement('div');
  content.append(textNode('strong', `${money(withdrawal.cents)} → ${withdrawal.receive}`), textNode('p', `${withdrawal.id.slice(0, 8)} · ${date(withdrawal.created)}`));
  if (withdrawal.reference) content.append(textNode('p', `Tham chiếu · ${withdrawal.reference}`));
  row.append(content, textNode('span', statusLabels[withdrawal.status] || withdrawal.status, `status ${withdrawal.status}`));
  return row;
}
function renderOffers() {
  const offers = state.config.offers.filter(offer => state.filter === 'all' || offer.category === state.filter);
  $('#offer-count').textContent = `${offers.length} nhiệm vụ${state.config.mode === 'demo' ? ' mẫu' : ''}`;
  $('#offer-grid').replaceChildren();
  if (!offers.length) {
    $('#offer-grid').append(textNode('p', state.config.mode === 'live' ? 'Đối tác quảng cáo đang chờ kết nối. Chưa có nhiệm vụ thật.' : 'Chưa có nhiệm vụ trong nhóm này.', 'form-note'));
  }
  offers.forEach((offer, index) => {
    const card = textNode('article', '', 'offer-card');
    const visual = textNode('div', '', `offer-visual ${['', 'violet', 'peach'][index % 3]}`);
    visual.setAttribute('aria-hidden', 'true');
    visual.append(textNode('div', offer.icon, 'offer-glyph'));
    const content = textNode('div', '', 'offer-content');
    const meta = textNode('div', '', 'offer-meta');
    meta.append(textNode('span', offer.category.toUpperCase()), textNode('span', `◷ ${offer.minutes} · mẫu`));
    const bottom = textNode('div', '', 'offer-bottom');
    const claimed = state.user?.claims.includes(offer.id);
    const button = textNode('button', claimed ? 'Đã nhận ✓' : 'Xem nhiệm vụ ↗', 'button');
    button.disabled = !!claimed;
    button.addEventListener('click', () => openOffer(offer));
    bottom.append(textNode('strong', money(offer.cents)), button);
    content.append(meta, textNode('h3', offer.name), textNode('p', offer.description), bottom);
    card.append(visual, content);
    $('#offer-grid').append(card);
  });
}
function requireUser() {
  if (state.user) return true;
  $('#auth-dialog').showModal();
  return false;
}
function openOffer(offer) {
  if (!requireUser()) return;
  state.offer = offer;
  $('#offer-title').textContent = offer.name;
  $('#offer-detail').textContent = offer.description;
  $('#offer-reward').textContent = money(offer.cents);
  $('#offer-dialog').showModal();
}
function previewWithdrawal() {
  const form = $('#withdraw-form');
  const usdt = form.elements.method.value === 'usdt';
  $('#destination-label').firstChild.textContent = usdt ? 'Địa chỉ ví USDT · mạng BEP20' : 'Ngân hàng · số tài khoản · tên chủ tài khoản';
  form.elements.destination.placeholder = usdt ? '0x…' : 'Ví dụ · Vietcombank / 0123456789 / NGUYEN VAN A';
  const amount = Number(form.elements.amount.value);
  const receive = usdt ? `${amount.toFixed(2)} USDT` : `${Math.floor(amount * state.config.rate).toLocaleString('vi-VN')} VND`;
  $('#withdraw-preview').textContent = amount >= 5 ? `Dự kiến nhận thử nghiệm ${receive}.` : 'Mức rút thử nghiệm tối thiểu 5 USD.';
}
async function loadAdmin() {
  try {
    const withdrawals = await api('/api/admin/withdrawals');
    $('#admin-list').replaceChildren();
    if (!withdrawals.length) $('#admin-list').append(textNode('p', 'Chưa có yêu cầu rút.', 'form-note'));
    for (const withdrawal of withdrawals) {
      const card = textNode('div', '', 'surface');
      card.append(textNode('p', withdrawal.email, 'form-note'), withdrawalRow(withdrawal), textNode('p', withdrawal.destination, 'form-note'));
      if (withdrawal.status === 'pending') {
        const actions = textNode('div', '', 'admin-actions');
        const reference = document.createElement('input');
        reference.placeholder = 'Mã tham chiếu thử nghiệm';
        reference.setAttribute('aria-label', 'Mã tham chiếu thử nghiệm');
        reference.maxLength = 200;
        actions.append(reference);
        for (const [action, label] of [['paid', 'Ghi nhận đã xử lý mẫu'], ['rejected', 'Từ chối & hoàn tiền']]) {
          const button = textNode('button', label, 'button');
          button.addEventListener('click', async () => {
            if (!confirm(`${label} cho lệnh ${withdrawal.id.slice(0, 8)}?`)) return;
            button.disabled = true;
            try {
              await api('/api/admin/resolve', { id: withdrawal.id, action, reference: reference.value });
              await Promise.all([loadAdmin(), refreshUser()]);
              notify('Đã cập nhật lệnh thử nghiệm.');
            } catch (error) { notify(error.message); }
            finally { button.disabled = false; }
          });
          actions.append(button);
        }
        card.append(actions);
      }
      $('#admin-list').append(card);
    }
  } catch (error) { notify(error.message); }
}
document.querySelectorAll('[data-tab]').forEach(button => button.addEventListener('click', () => showTab(button.dataset.tab)));
document.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => document.getElementById(button.dataset.close).close()));
document.querySelectorAll('[data-filter]').forEach(button => button.addEventListener('click', () => {
  state.filter = button.dataset.filter;
  document.querySelectorAll('.filter').forEach(filter => filter.classList.toggle('active', filter === button));
  renderOffers();
}));
$('#auth-button').addEventListener('click', () => $('#auth-dialog').showModal());
$('#explore').addEventListener('click', () => $('#offer-list-heading').scrollIntoView({ behavior: 'smooth', block: 'start' }));
$('#switch-auth').addEventListener('click', () => {
  state.register = !state.register;
  $('#name-label').hidden = !state.register;
  $('#auth-form').elements.name.required = state.register;
  $('#auth-form').elements.password.autocomplete = state.register ? 'new-password' : 'current-password';
  $('#auth-title').textContent = state.register ? 'Tạo tài khoản' : 'Đăng nhập';
  $('#auth-submit').textContent = state.register ? 'Tạo tài khoản' : 'Đăng nhập';
  $('#switch-auth').textContent = state.register ? 'Đã có tài khoản? Đăng nhập' : 'Chưa có tài khoản? Đăng ký';
  $('#auth-error').textContent = '';
});
$('#auth-form').addEventListener('submit', async event => {
  event.preventDefault();
  $('#auth-submit').disabled = true;
  $('#auth-error').textContent = '';
  try {
    await api(state.register ? '/api/register' : '/api/login', Object.fromEntries(new FormData(event.target)));
    await refreshUser();
    $('#auth-dialog').close();
    event.target.reset();
    notify('Đã đăng nhập. Chào mừng bạn!');
  } catch (error) { $('#auth-error').textContent = error.message; }
  finally { $('#auth-submit').disabled = false; }
});
$('#logout').addEventListener('click', async () => {
  try {
    await api('/api/logout', {});
    state.user = null;
    renderUser();
    showTab('offers');
  } catch (error) { notify(error.message); }
});
$('#claim-button').addEventListener('click', async () => {
  $('#claim-button').disabled = true;
  try {
    await api('/api/demo/claim', { offerId: state.offer.id });
    await refreshUser();
    $('#offer-dialog').close();
    notify('Phần thưởng mẫu đã được ghi vào ví.');
  } catch (error) { notify(error.message); }
  finally { $('#claim-button').disabled = false; }
});
$('#withdraw-form').addEventListener('input', previewWithdrawal);
$('#withdraw-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (!requireUser()) return;
  const button = event.target.querySelector('button');
  const fields = Object.fromEntries(new FormData(event.target));
  const serialized = JSON.stringify(fields);
  if (state.requestBody !== serialized) {
    state.requestKey = crypto.randomUUID();
    state.requestBody = serialized;
  }
  button.disabled = true;
  try {
    await api('/api/withdraw', { ...fields, requestKey: state.requestKey });
    state.requestBody = null;
    event.target.reset();
    await refreshUser();
    previewWithdrawal();
    notify('Đã tạo yêu cầu rút thử nghiệm.');
  } catch (error) { notify(error.message); }
  finally { button.disabled = false; }
});
$('#refresh-admin').addEventListener('click', loadAdmin);
function showInfo(title, body) {
  $('#info-title').textContent = title;
  $('#info-body').textContent = body;
  $('#info-dialog').showModal();
}
$('#terms-button').addEventListener('click', () => showInfo('Điều kiện bản thử nghiệm', 'Bin Rewards hiện là bản thử nghiệm. Nhiệm vụ, số dư và lệnh rút mẫu không có giá trị thanh toán.\n\nMỗi nhiệm vụ mẫu được ghi nhận một lần trên mỗi tài khoản. Quản trị có thể đánh dấu hoàn tất hoặc từ chối lệnh rút mẫu. Lệnh bị từ chối được hoàn số dư.\n\nĐể mở dịch vụ thật, chủ website cần hoàn tất hợp đồng nhà cung cấp, điều kiện thưởng, chính sách xử lý khiếu nại, phí và kênh chi trả.'));
$('#privacy-button').addEventListener('click', () => showInfo('Dữ liệu trong bản thử nghiệm', 'Website lưu email, tên hiển thị, mật khẩu đã băm, phiên đăng nhập, lịch sử giao dịch và thông tin nhận tiền bạn nhập. Dữ liệu được lưu trên máy chủ vận hành website.\n\nCookie phiên đăng nhập có thời hạn 7 ngày. Máy chủ ghi địa chỉ IP để giới hạn đăng nhập và nhật ký truy cập.\n\nTrong quá trình thử nghiệm, hãy dùng thông tin ngân hàng và ví mẫu. Chính sách lưu trữ, liên hệ và yêu cầu xóa dữ liệu cần được chủ website hoàn thiện trước khi mở dịch vụ thật.'));
async function initialize() {
  try {
    state.config = await api('/api/config');
    $('#mode-label').textContent = state.config.mode === 'demo' ? 'Bin Rewards · Bản thử nghiệm' : 'Bin Rewards';
    $('#demo-banner').hidden = state.config.mode !== 'demo';
    document.querySelectorAll('.demo-tag').forEach(tag => { tag.hidden = state.config.mode !== 'demo'; });
    $('#rate-label').textContent = `Tỷ giá mô phỏng 1 USD = ${state.config.rate.toLocaleString('vi-VN')} VND`;
    renderUser();
    previewWithdrawal();
    const response = await fetch('/api/me');
    if (response.ok) { state.user = await response.json(); renderUser(); }
    else if (response.status !== 401) notify('Chưa thể tải tài khoản. Hãy tải lại trang.');
  } catch (error) {
    $('#mode-label').textContent = 'Chưa kết nối máy chủ';
    $('#offer-grid').replaceChildren(textNode('p', 'Khởi động máy chủ Python theo README để sử dụng website.', 'form-note'));
    notify('Chưa kết nối được API. Vui lòng tải lại trang khi máy chủ sẵn sàng.');
  }
}
initialize();
