/**
 * Collections Feature
 * Manages note collections with drag-and-drop support
 */
const CollectionsFeature = {
    collections: [],
    isInitialized: false,

    async init() {
        await this.loadCollections();
        this.renderCollectionsList();
        this.setupDropZones();
        this.isInitialized = true;
    },

    async loadCollections() {
        try {
            const data = await API.collections.getAll();
            this.collections = data.collections || [];
        } catch (error) {
            console.error('Failed to load collections:', error);
        }
    },

    renderCollectionsList() {
        const container = document.getElementById('collections-list');
        if (!container) return;

        if (this.collections.length === 0) {
            container.innerHTML = `
                <div class="collections-header">
                    <h4>Collections</h4>
                    <button class="btn btn-icon btn-sm" onclick="CollectionsFeature.showCreateModal()" title="Create Collection">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
                            <path d="M12 5v14M5 12h14"/>
                        </svg>
                    </button>
                </div>
                <p class="empty-state-small">No collections yet</p>
            `;
            return;
        }

        container.innerHTML = `
            <div class="collections-header">
                <h4>Collections</h4>
                <button class="btn btn-icon btn-sm" onclick="CollectionsFeature.showCreateModal()" title="Create Collection">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" width="16" height="16">
                        <path d="M12 5v14M5 12h14"/>
                    </svg>
                </button>
            </div>
            <div class="collections-items">
                ${this.collections.map(c => `
                    <div class="collection-item"
                         data-collection-id="${c.id}"
                         onclick="CollectionsFeature.filterByCollection(${c.id})"
                         ondragover="CollectionsFeature.handleDragOver(event)"
                         ondragleave="CollectionsFeature.handleDragLeave(event)"
                         ondrop="CollectionsFeature.handleDrop(event, ${c.id})">
                        <span class="collection-name">${this.escapeHtml(c.name)}</span>
                        <span class="collection-count">${c.note_count || 0}</span>
                    </div>
                `).join('')}
            </div>
        `;
    },

    setupDropZones() {
        // Make note cards draggable after they're rendered
        const observer = new MutationObserver(() => {
            document.querySelectorAll('.note-card:not([draggable])').forEach(card => {
                card.draggable = true;
                card.addEventListener('dragstart', (e) => {
                    e.dataTransfer.setData('text/plain', card.dataset.id);
                    card.classList.add('dragging');
                });
                card.addEventListener('dragend', () => {
                    card.classList.remove('dragging');
                });
            });
        });

        const notesList = document.getElementById('notesList');
        if (notesList) {
            observer.observe(notesList, { childList: true, subtree: true });
        }

        // Initial setup for existing cards
        document.querySelectorAll('.note-card').forEach(card => {
            card.draggable = true;
            card.addEventListener('dragstart', (e) => {
                e.dataTransfer.setData('text/plain', card.dataset.id);
                card.classList.add('dragging');
            });
            card.addEventListener('dragend', () => {
                card.classList.remove('dragging');
            });
        });
    },

    handleDragOver(e) {
        e.preventDefault();
        e.currentTarget.classList.add('drag-over');
    },

    handleDragLeave(e) {
        e.currentTarget.classList.remove('drag-over');
    },

    async handleDrop(e, collectionId) {
        e.preventDefault();
        e.currentTarget.classList.remove('drag-over');

        const noteId = parseInt(e.dataTransfer.getData('text/plain'));
        if (!noteId) return;

        await this.addNoteToCollection(noteId, collectionId);
    },

    async filterByCollection(collectionId) {
        try {
            const data = await API.collections.get(collectionId);
            const notes = data.notes || [];

            // Update the notes list to show only these notes
            NotesList.notes = notes;
            NotesList.render();
            NotesList.updateCount(notes.length);

            Toast.info(`Showing ${notes.length} note(s) in collection`);
        } catch (error) {
            ErrorHandler.handle(error, 'CollectionsFeature.filterByCollection');
        }
    },

    // Mobile fallback: long-press opens modal
    showAddToCollectionModal(noteId) {
        if (this.collections.length === 0) {
            Toast.info('No collections available. Create one first.');
            return;
        }

        const options = this.collections.map(c =>
            `<button class="btn btn-block" onclick="CollectionsFeature.addNoteToCollection(${noteId}, ${c.id}); Modal.close();">
                ${this.escapeHtml(c.name)}
            </button>`
        ).join('');

        Modal.create({
            title: 'Add to Collection',
            content: `<div class="collection-options">${options}</div>`,
            actions: [
                { label: 'Cancel', className: 'btn-secondary', handler: () => Modal.close() }
            ]
        });
    },

    showCreateModal() {
        Modal.create({
            title: 'Create Collection',
            content: `
                <div class="form-group">
                    <label for="collectionName">Name</label>
                    <input type="text" id="collectionName" class="form-input" placeholder="Collection name" autofocus>
                </div>
                <div class="form-group">
                    <label for="collectionDescription">Description (optional)</label>
                    <textarea id="collectionDescription" class="form-input" placeholder="Description"></textarea>
                </div>
            `,
            actions: [
                { label: 'Cancel', className: 'btn-secondary', handler: () => Modal.close() },
                { label: 'Create', className: 'btn-primary', handler: () => this.createCollection() }
            ]
        });
    },

    async createCollection() {
        const name = document.getElementById('collectionName').value.trim();
        const description = document.getElementById('collectionDescription').value.trim();

        if (!name) {
            Toast.error('Name is required');
            return;
        }

        try {
            await API.collections.create({ name, description });
            Toast.success('Collection created');
            Modal.close();
            await this.loadCollections();
            this.renderCollectionsList();
        } catch (error) {
            ErrorHandler.handle(error, 'CollectionsFeature.createCollection');
        }
    },

    async addNoteToCollection(noteId, collectionId) {
        try {
            await API.collections.addNote(collectionId, noteId);
            Toast.success('Note added to collection');

            // Update count locally
            const collection = this.collections.find(c => c.id === collectionId);
            if (collection) {
                collection.note_count = (collection.note_count || 0) + 1;
                this.renderCollectionsList();
            }
        } catch (error) {
            ErrorHandler.handle(error, 'CollectionsFeature.addNoteToCollection');
        }
    },

    async removeNoteFromCollection(noteId, collectionId) {
        try {
            await API.collections.removeNote(collectionId, noteId);
            Toast.success('Note removed from collection');

            // Update count locally
            const collection = this.collections.find(c => c.id === collectionId);
            if (collection && collection.note_count > 0) {
                collection.note_count--;
                this.renderCollectionsList();
            }
        } catch (error) {
            ErrorHandler.handle(error, 'CollectionsFeature.removeNoteFromCollection');
        }
    },

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
};

window.CollectionsFeature = CollectionsFeature;
