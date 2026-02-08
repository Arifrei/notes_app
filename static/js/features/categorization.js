/**
 * Categorization Feature
 * Handles user categorization of ambiguous items from AI processing
 */
const CategorizationFeature = {
    currentNoteId: null,
    pendingItems: [],

    /**
     * Show categorization modal for ambiguous items
     */
    showCategorization(noteId, ambiguousItems) {
        if (!ambiguousItems || ambiguousItems.length === 0) {
            return;
        }

        this.currentNoteId = noteId;
        this.pendingItems = ambiguousItems.map((item, idx) => ({
            ...item,
            id: idx,
            selectedSection: null
        }));

        const sectionLabels = {
            'ui_ux': 'UI/UX',
            'features': 'Features',
            'limitations': 'Limitations',
            'pricing': 'Pricing',
            'notes': 'Notes'
        };

        const itemsHtml = this.pendingItems.map(item => {
            const optionsHtml = item.possible_sections.map(section => `
                <label class="categorization-option">
                    <input type="radio" name="item-${item.id}" value="${section}">
                    <span>${sectionLabels[section] || section}</span>
                </label>
            `).join('');

            return `
                <div class="categorization-item" data-item-id="${item.id}">
                    <div class="categorization-text">"${this.escapeHtml(item.text)}"</div>
                    ${item.reason ? `<div class="categorization-reason text-muted">${this.escapeHtml(item.reason)}</div>` : ''}
                    <div class="categorization-options">
                        ${optionsHtml}
                    </div>
                </div>
            `;
        }).join('');

        const modal = Modal.create({
            title: 'Categorize Items',
            size: 'medium',
            content: `
                <div class="categorization-panel">
                    <p class="text-muted" style="margin-bottom: var(--spacing-md);">
                        Some items could belong in multiple sections. Please choose the best fit:
                    </p>
                    ${itemsHtml}
                </div>
            `,
            actions: [
                {
                    label: 'Skip',
                    className: 'btn-secondary',
                    handler: () => {
                        modal.close();
                        this.reset();
                    }
                },
                {
                    label: 'Apply',
                    className: 'btn-primary',
                    handler: async () => {
                        await this.applyCategorizations();
                        modal.close();
                    }
                }
            ]
        });

        // Add event listeners for radio buttons
        modal.element.querySelectorAll('input[type="radio"]').forEach(radio => {
            radio.addEventListener('change', (e) => {
                const itemId = parseInt(e.target.name.replace('item-', ''));
                const section = e.target.value;
                this.pendingItems[itemId].selectedSection = section;

                // Visual feedback
                const container = e.target.closest('.categorization-item');
                container.querySelectorAll('.categorization-option').forEach(opt => {
                    opt.classList.remove('selected');
                });
                e.target.closest('.categorization-option').classList.add('selected');
            });
        });
    },

    /**
     * Apply the user's categorization choices
     */
    async applyCategorizations() {
        const categorized = this.pendingItems.filter(item => item.selectedSection);

        if (categorized.length === 0) {
            Toast.show('No items categorized', 'info');
            this.reset();
            return;
        }

        try {
            // Get current note content
            const noteData = await API.notes.get(this.currentNoteId);
            const note = noteData.note;

            let content = note.display_text || note.raw_text || '';

            // Add categorized items to appropriate sections
            for (const item of categorized) {
                const sectionHeader = `## ${this.getSectionTitle(item.selectedSection)}`;

                if (content.includes(sectionHeader)) {
                    // Append to existing section
                    const regex = new RegExp(`(${sectionHeader}\\n)([\\s\\S]*?)(?=\\n## |$)`);
                    content = content.replace(regex, (match, header, sectionContent) => {
                        return `${header}${sectionContent.trim()}\n- ${item.text}\n`;
                    });
                } else {
                    // Add new section at end
                    content += `\n\n${sectionHeader}\n- ${item.text}`;
                }
            }

            // Update note
            await API.notes.update(this.currentNoteId, { content });

            // Reload note in editor
            if (window.Editor && window.Editor.currentNote?.id === this.currentNoteId) {
                window.Editor.loadNote(this.currentNoteId);
            }

            Toast.show(`${categorized.length} item(s) categorized`, 'success');

        } catch (error) {
            console.error('Categorization failed:', error);
            Toast.show('Failed to apply categorizations', 'error');
        }

        this.reset();
    },

    /**
     * Get section title for display
     */
    getSectionTitle(sectionType) {
        const titles = {
            'ui_ux': 'UI/UX',
            'features': 'Features',
            'limitations': 'Limitations',
            'pricing': 'Pricing',
            'notes': 'Notes'
        };
        return titles[sectionType] || sectionType;
    },

    /**
     * Reset state
     */
    reset() {
        this.currentNoteId = null;
        this.pendingItems = [];
    },

    /**
     * Escape HTML
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
};

window.CategorizationFeature = CategorizationFeature;
