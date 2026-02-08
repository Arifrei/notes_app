/**
 * Modal dialog system
 */
const Modal = {
    overlay: null,
    modal: null,
    titleEl: null,
    bodyEl: null,
    footerEl: null,
    activeModals: [],

    init() {
        this.overlay = document.getElementById('modalOverlay');
        this.modal = document.getElementById('modal');
        this.titleEl = document.getElementById('modalTitle');
        this.bodyEl = document.getElementById('modalBody');
        this.footerEl = document.getElementById('modalFooter');

        // Close on overlay click
        this.overlay.addEventListener('click', (e) => {
            if (e.target === this.overlay) {
                this.close();
            }
        });

        // Close button
        document.getElementById('modalClose').addEventListener('click', () => {
            this.close();
        });

        // Close on Escape key
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && !this.overlay.classList.contains('hidden')) {
                this.close();
            }
        });
    },

    /**
     * Create a new modal and return a handle to it
     * @param {Object} options - Modal options
     * @param {string} options.title - Modal title
     * @param {string|HTMLElement} options.content - Modal body content
     * @param {string} options.size - Modal size ('default', 'large')
     * @param {Array} options.actions - Footer buttons [{label, className, handler}]
     * @returns {Object} Modal handle with close() method and element reference
     */
    create({ title, content, size = 'default', actions = [] }) {
        if (!this.overlay) this.init();

        // Set size class
        this.modal.classList.remove('large');
        if (size === 'large') {
            this.modal.classList.add('large');
        }

        this.titleEl.textContent = title;

        // Set content
        if (typeof content === 'string') {
            this.bodyEl.innerHTML = content;
        } else {
            this.bodyEl.innerHTML = '';
            this.bodyEl.appendChild(content);
        }

        // Set action buttons
        this.footerEl.innerHTML = '';
        const modalHandle = {
            element: this.modal,
            close: () => this.close()
        };

        actions.forEach(action => {
            const button = document.createElement('button');
            button.className = `btn ${action.className || ''}`;
            button.textContent = action.label;
            button.addEventListener('click', () => {
                if (action.handler) action.handler();
            });
            this.footerEl.appendChild(button);
        });

        this.overlay.classList.remove('hidden');
        return modalHandle;
    },

    /**
     * Show a modal dialog (legacy API)
     * @param {Object} options - Modal options
     * @param {string} options.title - Modal title
     * @param {string|HTMLElement} options.content - Modal body content
     * @param {Array} options.buttons - Footer buttons [{label, type, onClick}]
     */
    show({ title, content, buttons = [] }) {
        if (!this.overlay) this.init();

        this.modal.classList.remove('large');
        this.titleEl.textContent = title;

        // Set content
        if (typeof content === 'string') {
            this.bodyEl.innerHTML = content;
        } else {
            this.bodyEl.innerHTML = '';
            this.bodyEl.appendChild(content);
        }

        // Set buttons
        this.footerEl.innerHTML = '';
        buttons.forEach(btn => {
            const button = document.createElement('button');
            button.className = `btn ${btn.type === 'primary' ? 'btn-primary' : ''}`;
            button.textContent = btn.label;
            button.addEventListener('click', () => {
                if (btn.onClick) btn.onClick();
                if (btn.closeOnClick !== false) this.close();
            });
            this.footerEl.appendChild(button);
        });

        this.overlay.classList.remove('hidden');
    },

    /**
     * Close the modal
     */
    close() {
        if (this.overlay) {
            this.overlay.classList.add('hidden');
            this.modal.classList.remove('large');
        }
    },

    /**
     * Show a confirmation dialog
     * @param {string} message - Confirmation message
     * @param {Function} onConfirm - Callback on confirm
     * @param {Function} onCancel - Callback on cancel
     */
    confirm(message, onConfirm, onCancel) {
        this.show({
            title: 'Confirm',
            content: `<p>${message}</p>`,
            buttons: [
                { label: 'Cancel', onClick: onCancel },
                { label: 'Confirm', type: 'primary', onClick: onConfirm }
            ]
        });
    },

    /**
     * Show a prompt dialog
     * @param {string} title - Prompt title
     * @param {string} placeholder - Input placeholder
     * @param {Function} onSubmit - Callback with input value
     */
    prompt(title, placeholder, onSubmit) {
        const content = document.createElement('div');
        content.innerHTML = `
            <input type="text" class="modal-input" placeholder="${placeholder}" style="width: 100%;">
        `;
        const input = content.querySelector('input');

        this.show({
            title,
            content,
            buttons: [
                { label: 'Cancel' },
                {
                    label: 'Submit',
                    type: 'primary',
                    onClick: () => onSubmit(input.value)
                }
            ]
        });

        // Focus input after modal opens
        setTimeout(() => input.focus(), 100);

        // Submit on Enter
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                onSubmit(input.value);
                this.close();
            }
        });
    }
};

window.Modal = Modal;
