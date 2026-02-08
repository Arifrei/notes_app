/**
 * Voice Recording Feature
 * Handles browser audio recording and transcription
 */
const VoiceRecorder = {
    mediaRecorder: null,
    audioChunks: [],
    isRecording: false,
    recordingStartTime: null,
    timerInterval: null,

    /**
     * Initialize voice recording UI
     */
    init() {
        // Create voice button in header if it doesn't exist
        this.createVoiceButton();
    },

    /**
     * Create the voice recording button
     */
    createVoiceButton() {
        const headerActions = document.querySelector('.sidebar-left .sidebar-header .header-actions');
        if (!headerActions) return;

        // Check if button already exists
        if (document.getElementById('voiceRecordBtn')) return;

        const btn = document.createElement('button');
        btn.id = 'voiceRecordBtn';
        btn.className = 'btn btn-secondary';
        btn.innerHTML = `
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
                <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
                <line x1="12" y1="19" x2="12" y2="23"/>
                <line x1="8" y1="23" x2="16" y2="23"/>
            </svg>
            <span>Record</span>
        `;
        btn.title = 'Record voice note';
        btn.addEventListener('click', () => this.toggleRecording());

        // Insert before the new note button
        const newNoteBtn = document.getElementById('newNoteBtn');
        if (newNoteBtn) {
            headerActions.insertBefore(btn, newNoteBtn);
        } else {
            headerActions.appendChild(btn);
        }
    },

    /**
     * Toggle recording state
     */
    async toggleRecording() {
        if (this.isRecording) {
            this.stopRecording();
        } else {
            await this.startRecording();
        }
    },

    /**
     * Start recording audio
     */
    async startRecording() {
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });

            this.mediaRecorder = new MediaRecorder(stream, {
                mimeType: this.getSupportedMimeType()
            });

            this.audioChunks = [];
            this.isRecording = true;
            this.recordingStartTime = Date.now();

            this.mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    this.audioChunks.push(event.data);
                }
            };

            this.mediaRecorder.onstop = () => {
                this.processRecording();
            };

            this.mediaRecorder.start(1000); // Collect data every second
            this.updateUI(true);
            this.startTimer();

            Toast.show('Recording started...', 'info');

        } catch (error) {
            console.error('Failed to start recording:', error);
            if (error.name === 'NotAllowedError') {
                Toast.show('Microphone access denied. Please allow microphone access.', 'error');
            } else {
                Toast.show('Failed to start recording. Please try again.', 'error');
            }
        }
    },

    /**
     * Stop recording
     */
    stopRecording() {
        if (this.mediaRecorder && this.isRecording) {
            this.mediaRecorder.stop();
            this.mediaRecorder.stream.getTracks().forEach(track => track.stop());
            this.isRecording = false;
            this.updateUI(false);
            this.stopTimer();
        }
    },

    /**
     * Process the recorded audio
     */
    async processRecording() {
        if (this.audioChunks.length === 0) {
            Toast.show('No audio recorded', 'error');
            return;
        }

        const audioBlob = new Blob(this.audioChunks, {
            type: this.getSupportedMimeType()
        });

        // Show modal with options
        this.showTranscriptionModal(audioBlob);
    },

    /**
     * Show modal with transcription options
     */
    showTranscriptionModal(audioBlob) {
        const modal = Modal.create({
            title: 'Voice Recording',
            content: `
                <div class="voice-modal">
                    <p>Recording complete. What would you like to do?</p>
                    <div class="voice-options">
                        <label class="voice-option">
                            <input type="radio" name="voice-action" value="transcribe" checked>
                            <span>Just transcribe (paste into current note)</span>
                        </label>
                        <label class="voice-option">
                            <input type="radio" name="voice-action" value="meeting">
                            <span>Create meeting note from transcript</span>
                        </label>
                        <label class="voice-option">
                            <input type="radio" name="voice-action" value="general">
                            <span>Create general note from transcript</span>
                        </label>
                    </div>
                    <div class="voice-preview">
                        <audio controls></audio>
                    </div>
                </div>
            `,
            actions: [
                {
                    label: 'Cancel',
                    className: 'btn-secondary',
                    handler: () => modal.close()
                },
                {
                    label: 'Process',
                    className: 'btn-primary',
                    handler: async () => {
                        const action = document.querySelector('input[name="voice-action"]:checked').value;
                        modal.close();
                        await this.transcribe(audioBlob, action);
                    }
                }
            ]
        });

        // Set up audio preview
        const audioEl = modal.element.querySelector('audio');
        audioEl.src = URL.createObjectURL(audioBlob);
    },

    /**
     * Transcribe the audio
     */
    async transcribe(audioBlob, action) {
        Toast.show('Transcribing audio...', 'info');

        try {
            let response;

            if (action === 'transcribe') {
                // Just transcribe, don't create a note
                response = await API.voice.transcribe(audioBlob, false);

                // Paste into current note or clipboard
                if (window.Editor && window.Editor.editorReady && window.Editor.currentNote && window.Editor.contentEditor) {
                    // Append to current note content using Tiptap commands
                    const isEmpty = window.Editor.contentEditor.isEmpty;
                    const prefix = isEmpty ? '' : '\n\n';
                    window.Editor.contentEditor.commands.insertContent(prefix + response.transcript);
                    Toast.show('Transcript added to note', 'success');
                    window.Editor.markDirty();
                    window.Editor.scheduleSave();
                } else if (window.Editor && window.Editor.currentNote && !window.Editor.editorReady) {
                    // Editor not ready - copy to clipboard as fallback
                    await navigator.clipboard.writeText(response.transcript);
                    Toast.show('Editor not ready. Transcript copied to clipboard', 'warning');
                } else {
                    // Copy to clipboard
                    await navigator.clipboard.writeText(response.transcript);
                    Toast.show('Transcript copied to clipboard', 'success');
                }
            } else {
                // Create a note from the transcript
                const noteType = action === 'meeting' ? 'meeting' : 'general';

                try {
                    response = await API.voice.transcribe(audioBlob, true, noteType);

                    // Refresh notes list and select the new note
                    await NotesList.refresh();
                    if (response.note) {
                        NotesList.selectNote(response.note.id);
                        Toast.show(`${noteType === 'meeting' ? 'Meeting' : 'General'} note created`, 'success');
                    }
                } catch (noteError) {
                    console.error('Note creation failed:', noteError);

                    // If note creation failed but we have a transcript, copy to clipboard
                    if (response && response.transcript) {
                        await navigator.clipboard.writeText(response.transcript);
                        Toast.show('Note creation failed. Transcript copied to clipboard.', 'warning');
                    } else {
                        // Handle duplicate detection
                        if (noteError.status === 409 && noteError.data?.status === 'duplicate_detected') {
                            if (typeof DuplicatesFeature !== 'undefined') {
                                DuplicatesFeature.showCreationWarning(noteError.data.duplicates);
                            } else {
                                Toast.warning('Potential duplicate detected');
                            }
                        } else {
                            Toast.show('Failed to create note. Please try again.', 'error');
                        }
                    }
                }
            }

        } catch (error) {
            console.error('Transcription failed:', error);

            // Provide clear error message based on error type
            if (error.status === 0) {
                Toast.show('Network error. Please check your connection.', 'error');
            } else if (error.message && error.message.includes('Whisper')) {
                Toast.show('Transcription service unavailable. Please try again later.', 'error');
            } else {
                Toast.show('Transcription failed. Please try again.', 'error');
            }
        }
    },

    /**
     * Get supported MIME type for recording
     */
    getSupportedMimeType() {
        const types = [
            'audio/webm;codecs=opus',
            'audio/webm',
            'audio/ogg;codecs=opus',
            'audio/mp4'
        ];

        for (const type of types) {
            if (MediaRecorder.isTypeSupported(type)) {
                return type;
            }
        }

        return 'audio/webm'; // Default fallback
    },

    /**
     * Update UI based on recording state
     */
    updateUI(recording) {
        const btn = document.getElementById('voiceRecordBtn');
        if (!btn) return;

        if (recording) {
            btn.classList.add('recording');
            btn.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                    <rect x="6" y="6" width="12" height="12" rx="2"/>
                </svg>
                <span id="recordingTimer">0:00</span>
            `;
            btn.title = 'Stop recording';
        } else {
            btn.classList.remove('recording');
            btn.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
                    <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
                    <line x1="12" y1="19" x2="12" y2="23"/>
                    <line x1="8" y1="23" x2="16" y2="23"/>
                </svg>
                <span>Record</span>
            `;
            btn.title = 'Record voice note';
        }
    },

    /**
     * Start the recording timer
     */
    startTimer() {
        this.timerInterval = setInterval(() => {
            const elapsed = Math.floor((Date.now() - this.recordingStartTime) / 1000);
            const minutes = Math.floor(elapsed / 60);
            const seconds = elapsed % 60;
            const timerEl = document.getElementById('recordingTimer');
            if (timerEl) {
                timerEl.textContent = `${minutes}:${seconds.toString().padStart(2, '0')}`;
            }
        }, 1000);
    },

    /**
     * Stop the recording timer
     */
    stopTimer() {
        if (this.timerInterval) {
            clearInterval(this.timerInterval);
            this.timerInterval = null;
        }
    }
};

window.VoiceRecorder = VoiceRecorder;
