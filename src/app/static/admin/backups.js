// Backup section, shared by all admin panels.
// Differences are only loaded on a click: first the counts, then 50 entries at a time.
(function () {
    const section = document.getElementById('backups');
    const KINDS = { back: 'comes back', lost: 'is lost', changed: 'changes' };

    // Everything is set as text, never as HTML
    function el(tag, text, props) {
        const node = Object.assign(document.createElement(tag), props);
        if (text !== undefined) node.textContent = text;
        return node;
    }

    async function load(path) {
        const response = await fetch(section.dataset.url + path, {
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || `The server answered with ${response.status}.`);
        return data;
    }

    function tableRow(tag, cells) {
        const row = el('tr');
        cells.forEach(cell => {
            const node = el(tag);
            node.append(cell);
            row.append(node);
        });
        return row;
    }

    // One table of details, with a button for the next 50 entries
    function details(file, table) {
        const box = el('div', undefined, { className: 'backup-details' });
        const list = el('table');
        const more = el('button', 'Show more', { type: 'button', hidden: true });
        const problem = el('p', undefined, { hidden: true });
        let offset = 0;

        async function next() {
            more.disabled = true;
            problem.hidden = true;
            try {
                const page = await load(`/compare/${table}?file=${encodeURIComponent(file)}&offset=${offset}`);
                page.rows.forEach(r => list.append(tableRow('td', [r.entry, r.changes.join(', ') || KINDS[r.kind]])));
                offset += page.rows.length;
                more.hidden = !page.more;
            } catch (error) {
                problem.textContent = error.message;
                problem.hidden = false;
                more.hidden = false;
            }
            more.disabled = false;
        }

        more.addEventListener('click', next);
        box.append(list, problem, more);
        next();
        return box;
    }

    function counts(file, tables) {
        const table = el('table');
        table.append(tableRow('th', ['', KINDS.back, KINDS.lost, KINDS.changed, '']));
        tables.forEach(t => {
            let show = '';
            if (t.back + t.lost + t.changed > 0) {
                show = el('button', 'Show', { type: 'button' });
                show.addEventListener('click', () => {
                    const opened = row.nextElementSibling;
                    if (opened && opened.classList.contains('backup-opened')) {
                        opened.remove();
                        show.textContent = 'Show';
                        return;
                    }
                    const line = el('tr', undefined, { className: 'backup-opened' });
                    const cell = el('td', undefined, { colSpan: 5 });
                    cell.append(details(file, t.table));
                    line.append(cell);
                    row.after(line);
                    show.textContent = 'Hide';
                });
            }
            const row = tableRow('td', [t.label, String(t.back), String(t.lost), String(t.changed), show]);
            table.append(row);
        });
        return table;
    }

    function confirmation(file, time, result) {
        const form = el('form', undefined, { method: 'post', action: section.dataset.url + '/restore', className: 'backup-confirm' });
        const cancel = el('button', 'Cancel', { type: 'button', className: 'cancel' });
        const yes = el('button', `Yes, restore the backup from ${time}`, { type: 'submit', className: 'danger' });
        cancel.addEventListener('click', () => { result.hidden = true; });
        form.addEventListener('submit', () => { yes.disabled = true; });
        form.append(el('input', undefined, { type: 'hidden', name: 'file', value: file }), yes, cancel);
        return form;
    }

    async function open(row, restoring) {
        const { file, time } = row.dataset;
        const result = row.querySelector('.backup-result');
        const buttons = row.querySelectorAll(':scope > button');
        buttons.forEach(b => { b.disabled = true; });
        result.hidden = false;
        result.replaceChildren(el('p', 'Comparing...'));
        try {
            const { tables } = await load(`/compare?file=${encodeURIComponent(file)}`);
            if (tables.every(t => t.back + t.lost + t.changed === 0)) {
                result.replaceChildren(el('p', 'No differences for this module.'));
            } else {
                result.replaceChildren(el('p', 'Restoring this backup would change:'), counts(file, tables));
                if (restoring) result.append(confirmation(file, time, result));
            }
        } catch (error) {
            result.replaceChildren(el('p', error.message));
        }
        buttons.forEach(b => { b.disabled = false; });
    }

    section.addEventListener('click', event => {
        const button = event.target.closest('button[data-action]');
        if (!button) return;
        if (button.dataset.action === 'older') {
            section.querySelectorAll('.backup-older').forEach(row => { row.hidden = false; });
            button.remove();
        } else {
            open(button.closest('.backup-row'), button.dataset.action === 'restore');
        }
    });
})();
