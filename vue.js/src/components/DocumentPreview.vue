<script setup>
import axios from 'axios'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'

const props = defineProps({
	document: {
		type: Object,
		required: true,
	},
})

const emit = defineEmits(['close'])

const closeButton = ref(null)
const preview = ref(null)
const isLoading = ref(false)
const error = ref('')
const previousFocus = ref(null)

const filename = computed(
	() => props.document.name || props.document.filename || 'Document preview'
)
const extension = computed(() => filename.value.split('.').pop()?.toLowerCase())
const isPdf = computed(
	() =>
		props.document.mediaType === 'application/pdf' || extension.value === 'pdf'
)
const contentUrl = computed(
	() => `/api/documents/${encodeURIComponent(props.document.id)}/content`
)
const downloadUrl = computed(() => `${contentUrl.value}?download=true`)
const iframeUrl = computed(() => `${contentUrl.value}?download=false`)

const loadTextPreview = async () => {
	if (isPdf.value) return

	isLoading.value = true
	error.value = ''
	preview.value = null
	try {
		const response = await axios.get(
			`/api/documents/${encodeURIComponent(props.document.id)}/preview`
		)
		preview.value = response.data
	} catch (requestError) {
		console.error('Failed to load document preview:', requestError)
		error.value = 'Unable to load the document preview. You can still download the original file.'
	} finally {
		isLoading.value = false
	}
}

const close = () => emit('close')

const handleBackdropClick = event => {
	if (event.target === event.currentTarget) close()
}

const trapFocus = event => {
	if (event.key !== 'Tab') return
	const focusable = Array.from(
		event.currentTarget.querySelectorAll(
			'button:not([disabled]), a[href], iframe, [tabindex]:not([tabindex="-1"])'
		)
	)
	if (focusable.length === 0) return

	const first = focusable[0]
	const last = focusable[focusable.length - 1]
	if (event.shiftKey && document.activeElement === first) {
		event.preventDefault()
		last.focus()
	} else if (!event.shiftKey && document.activeElement === last) {
		event.preventDefault()
		first.focus()
	}
}

onMounted(async () => {
	previousFocus.value = document.activeElement
	await nextTick()
	closeButton.value?.focus()
	loadTextPreview()
})

onUnmounted(() => previousFocus.value?.focus?.())

watch(
	() => props.document.id,
	() => loadTextPreview()
)
</script>

<template>
	<div
		class="preview-backdrop"
		role="presentation"
		@click="handleBackdropClick"
		@keydown.esc="close"
	>
		<section
			class="preview-modal"
			role="dialog"
			aria-modal="true"
			:aria-labelledby="'preview-title-' + document.id"
			@keydown="trapFocus"
		>
			<header class="preview-header">
				<div class="preview-heading">
					<p class="preview-eyebrow">Document preview</p>
					<h2 :id="'preview-title-' + document.id">{{ filename }}</h2>
				</div>
				<button
					ref="closeButton"
					class="close-button"
					type="button"
					aria-label="Close document preview"
					@click="close"
				>
					<span aria-hidden="true">×</span>
				</button>
			</header>

			<div class="preview-body">
				<iframe
					v-if="isPdf"
					class="pdf-preview"
					:src="iframeUrl"
					:title="`Preview of ${filename}`"
				></iframe>
				<div v-else-if="isLoading" class="preview-state">
					<div class="spinner" aria-hidden="true"></div>
					<p>Loading document text…</p>
				</div>
				<div v-else-if="error" class="preview-state error-state" role="alert">
					<p>{{ error }}</p>
				</div>
				<div v-else class="text-preview">
					<p v-if="preview?.truncated" class="preview-notice">
						Showing the indexed text preview. Download the original for the complete document.
					</p>
					<pre>{{ preview?.text || 'No extracted text is available for this document.' }}</pre>
				</div>
			</div>

			<footer class="preview-footer">
				<a class="download-link" :href="downloadUrl">
					Download original
				</a>
				<button class="done-button" type="button" @click="close">Done</button>
			</footer>
		</section>
	</div>
</template>

<style scoped>
.preview-backdrop {
	position: fixed;
	inset: 0;
	z-index: 1000;
	display: flex;
	align-items: center;
	justify-content: center;
	padding: 1.5rem;
	background: rgba(2, 6, 23, 0.78);
	backdrop-filter: blur(4px);
}

.preview-modal {
	width: min(100%, 1000px);
	max-height: calc(100vh - 3rem);
	display: flex;
	flex-direction: column;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 14px;
	box-shadow: 0 24px 64px rgba(0, 0, 0, 0.45);
	overflow: hidden;
}

.preview-header,
.preview-footer {
	display: flex;
	align-items: center;
	justify-content: space-between;
	gap: 1rem;
	padding: 1rem 1.25rem;
	border-color: var(--border-color);
}

.preview-header { border-bottom: 1px solid var(--border-color); }
.preview-footer { border-top: 1px solid var(--border-color); }

.preview-heading { min-width: 0; }
.preview-eyebrow { margin: 0 0 0.15rem; color: var(--text-muted); font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.08em; }
.preview-heading h2 { margin: 0; color: var(--text-primary); font-size: 1.05rem; overflow-wrap: anywhere; }

.close-button,
.done-button,
.download-link {
	border-radius: 7px;
	font: inherit;
	font-weight: 600;
}

.close-button {
	width: 2.25rem;
	height: 2.25rem;
	flex: 0 0 auto;
	border: 1px solid var(--border-color);
	background: transparent;
	color: var(--text-secondary);
	font-size: 1.6rem;
	line-height: 1;
	cursor: pointer;
}

.close-button:hover,
.close-button:focus-visible { color: var(--text-primary); border-color: var(--primary-green); }

.preview-body { min-height: 22rem; overflow: auto; background: var(--bg-primary); }
.pdf-preview { display: block; width: 100%; height: min(70vh, 760px); border: 0; background: white; }

.text-preview { padding: 1.5rem; }
.text-preview pre { margin: 0; color: var(--text-secondary); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.875rem; line-height: 1.65; white-space: pre-wrap; overflow-wrap: anywhere; }
.preview-notice { margin: 0 0 1rem; padding: 0.75rem 1rem; color: var(--warning); background: rgba(245, 158, 11, 0.1); border: 1px solid rgba(245, 158, 11, 0.3); border-radius: 8px; }

.preview-state { min-height: 22rem; display: grid; place-content: center; gap: 1rem; padding: 2rem; color: var(--text-muted); text-align: center; }
.error-state { color: #fca5a5; }
.spinner { width: 2.25rem; height: 2.25rem; margin: 0 auto; border: 3px solid var(--border-color); border-top-color: var(--primary-green); border-radius: 50%; animation: spin 0.8s linear infinite; }

.download-link,
.done-button { padding: 0.6rem 0.9rem; text-decoration: none; cursor: pointer; }
.download-link { color: var(--primary-green); background: transparent; }
.download-link:hover, .download-link:focus-visible { color: var(--primary-light); text-decoration: underline; }
.done-button { border: 0; background: var(--primary-green); color: white; }
.done-button:hover, .done-button:focus-visible { background: var(--primary-dark); }

button:focus-visible, a:focus-visible { outline: 2px solid var(--primary-light); outline-offset: 2px; }

@media (max-width: 640px) {
	.preview-backdrop { padding: 0.75rem; }
	.preview-modal { max-height: calc(100vh - 1.5rem); }
	.preview-header, .preview-footer { padding: 0.85rem 1rem; }
	.pdf-preview { height: 62vh; }
}
</style>
