<script setup>
import axios from 'axios'
import { computed, ref } from 'vue'

const emit = defineEmits(['files-uploaded'])

const files = ref([])
const isDragging = ref(false)
const isUploading = ref(false)
const uploadProgress = ref({})
const fileInput = ref(null)

const allowedExtensions = ['.pdf', '.docx', '.txt', '.md']
const fileKey = file => `${file.name}:${file.size}:${file.lastModified}`
const progressEntries = computed(() =>
	files.value.map(file => ({
		key: fileKey(file),
		name: file.name,
		progress: uploadProgress.value[fileKey(file)] ?? 0,
	}))
)

const handleDragOver = e => {
	e.preventDefault()
	if (isUploading.value) return
	isDragging.value = true
}

const handleDragLeave = () => {
	isDragging.value = false
}

const handleDrop = e => {
	e.preventDefault()
	isDragging.value = false
	if (isUploading.value) return

	const droppedFiles = Array.from(e.dataTransfer.files)
	addFiles(droppedFiles)
}

const handleFileSelect = e => {
	const selectedFiles = Array.from(e.target.files)
	addFiles(selectedFiles)
	e.target.value = ''
}

const addFiles = newFiles => {
	if (isUploading.value) return

	const selectedFileKeys = new Set(files.value.map(fileKey))
	const validFiles = newFiles.filter(file => {
		const ext = `.${file.name.split('.').pop()?.toLowerCase()}`
		const key = fileKey(file)
		if (!allowedExtensions.includes(ext) || selectedFileKeys.has(key)) {
			return false
		}
		selectedFileKeys.add(key)
		return true
	})

	files.value = [...files.value, ...validFiles]
}

const removeFile = index => {
	const [removedFile] = files.value.splice(index, 1)
	if (removedFile) {
		delete uploadProgress.value[fileKey(removedFile)]
	}
}

const clearFiles = () => {
	files.value = []
	uploadProgress.value = {}
}

const formatFileSize = bytes => {
	if (bytes === 0) return '0 Bytes'
	const k = 1024
	const sizes = ['Bytes', 'KB', 'MB', 'GB']
	const i = Math.floor(Math.log(bytes) / Math.log(k))
	return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + ' ' + sizes[i]
}

const uploadFiles = async () => {
	if (files.value.length === 0 || isUploading.value) return

	isUploading.value = true
	const uploadedFileData = []

	// Initialize progress for all files
	uploadProgress.value = Object.fromEntries(files.value.map(file => [fileKey(file), 0]))

	try {
		// Use batch upload if multiple files, otherwise single upload
		if (files.value.length > 1) {
			const formData = new FormData()
			files.value.forEach(file => {
				formData.append('files', file)
			})

			const response = await axios.post('/api/upload-batch', formData, {
				onUploadProgress: progressEvent => {
					if (!progressEvent.total) return
					const percentCompleted = Math.round(
						(progressEvent.loaded * 100) / progressEvent.total
					)
					// Update all files with same progress during upload
					files.value.forEach(file => {
						uploadProgress.value[fileKey(file)] = percentCompleted
					})
				},
			})

			if (response.data.results) {
				response.data.results.forEach(result => {
					if (result.success) {
						uploadedFileData.push({
							id: result.file_id || Date.now(),
							name: result.filename,
							chunks: result.chunks_indexed || 0,
							timestamp: new Date().toLocaleString(),
						})
						const file = files.value.find(file => file.name === result.filename)
						if (file) uploadProgress.value[fileKey(file)] = 100
					} else {
						const file = files.value.find(file => file.name === result.filename)
						if (file) uploadProgress.value[fileKey(file)] = -1
					}
				})
				files.value.forEach(file => {
					if (uploadProgress.value[fileKey(file)] !== 100) {
						uploadProgress.value[fileKey(file)] = -1
					}
				})
			}
		} else {
			// Single file upload
			const file = files.value[0]
			const formData = new FormData()
			formData.append('file', file)

			const response = await axios.post('/api/upload', formData, {
				onUploadProgress: progressEvent => {
					if (!progressEvent.total) return
					const percentCompleted = Math.round(
						(progressEvent.loaded * 100) / progressEvent.total
					)
					uploadProgress.value[fileKey(file)] = percentCompleted
				},
			})

			if (response.data.success) {
				uploadedFileData.push({
					id: response.data.file_id || Date.now(),
					name: file.name,
					chunks: response.data.chunks_indexed || 0,
					timestamp: new Date().toLocaleString(),
				})
				uploadProgress.value[fileKey(file)] = 100
			} else {
				uploadProgress.value[fileKey(file)] = -1
			}
		}
	} catch (error) {
		console.error('Failed to upload files:', error)
		// Mark all files as failed
		files.value.forEach(file => {
			if (uploadProgress.value[fileKey(file)] !== 100) {
				uploadProgress.value[fileKey(file)] = -1
			}
		})
	}

	emit('files-uploaded', uploadedFileData)

	// Reset
	setTimeout(() => {
		clearFiles()
		isUploading.value = false
		if (fileInput.value) {
			fileInput.value.value = ''
		}
	}, 1500)
}

const openFilePicker = () => {
	if (isUploading.value) return
	fileInput.value?.click()
}
</script>

<template>
	<div class="file-upload">
		<div
			class="dropzone"
			:class="{ dragging: isDragging, uploading: isUploading }"
			@dragover="handleDragOver"
			@dragleave="handleDragLeave"
			@drop="handleDrop"
			@click="openFilePicker"
		>
			<input
				ref="fileInput"
				type="file"
				multiple
				accept=".pdf,.docx,.txt,.md"
				@change="handleFileSelect"
				style="display: none"
			/>

			<div v-if="!isUploading" class="dropzone-content">
				<svg
					class="upload-icon"
					viewBox="0 0 24 24"
					fill="none"
					stroke="currentColor"
				>
					<path
						stroke-linecap="round"
						stroke-linejoin="round"
						stroke-width="2"
						d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
					/>
				</svg>
				<h3 class="dropzone-title">Drop files here or click to browse</h3>
				<p class="dropzone-text">Supported formats: PDF, DOCX, TXT, MD</p>
				<p class="dropzone-hint">You can upload multiple files at once</p>
			</div>

			<div v-else class="uploading-content">
				<div class="spinner"></div>
				<p class="uploading-text">Uploading and indexing files...</p>
			</div>
		</div>

		<!-- Selected Files List -->
		<transition name="slide-up">
			<div v-if="files.length > 0 && !isUploading" class="files-selected">
				<div class="files-header">
					<h4 class="files-title">
						<svg
							class="files-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
							/>
						</svg>
						{{ files.length }} file{{ files.length > 1 ? 's' : '' }} selected
					</h4>
					<button class="btn-clear" @click.stop="clearFiles">Clear all</button>
				</div>

				<div class="file-items">
					<div v-for="(file, index) in files" :key="fileKey(file)" class="file-item">
						<svg
							class="file-item-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
							/>
						</svg>
						<div class="file-item-info">
							<span class="file-item-name">{{ file.name }}</span>
							<span class="file-item-size">{{
								formatFileSize(file.size)
							}}</span>
						</div>
						<button class="btn-remove" @click.stop="removeFile(index)">
							<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
								<path
									stroke-linecap="round"
									stroke-linejoin="round"
									stroke-width="2"
									d="M6 18L18 6M6 6l12 12"
								/>
							</svg>
						</button>
					</div>
				</div>

				<button
					class="btn-upload"
					:disabled="isUploading"
					@click.stop="uploadFiles"
				>
					<svg
						class="btn-icon"
						viewBox="0 0 24 24"
						fill="none"
						stroke="currentColor"
					>
						<path
							stroke-linecap="round"
							stroke-linejoin="round"
							stroke-width="2"
							d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"
						/>
					</svg>
					Upload & Index Files
				</button>
			</div>
		</transition>

		<!-- Upload Progress -->
		<transition name="fade">
			<div v-if="isUploading" class="upload-progress">
				<div
					v-for="entry in progressEntries"
					:key="entry.key"
					class="progress-item"
				>
					<div class="progress-info">
						<span class="progress-name">{{ entry.name }}</span>
						<span class="progress-percent">
							{{ entry.progress === -1 ? 'Failed' : entry.progress + '%' }}
						</span>
					</div>
					<div class="progress-bar">
						<div
							class="progress-fill"
							:class="{ error: entry.progress === -1 }"
							:style="{ width: entry.progress === -1 ? '100%' : entry.progress + '%' }"
						></div>
					</div>
				</div>
			</div>
		</transition>
	</div>
</template>

<style scoped>
.file-upload {
	width: 100%;
}

.dropzone {
	border: 2px dashed var(--border-color);
	border-radius: 16px;
	padding: 3rem 2rem;
	text-align: center;
	cursor: pointer;
	transition: all 0.3s ease;
	background: var(--bg-secondary);
}

.dropzone:hover {
	border-color: var(--primary-green);
	background: rgba(16, 185, 129, 0.05);
}

.dropzone.dragging {
	border-color: var(--primary-green);
	background: rgba(16, 185, 129, 0.1);
	transform: scale(1.02);
}

.dropzone.uploading {
	cursor: not-allowed;
	opacity: 0.8;
}

.dropzone-content {
	pointer-events: none;
}

.upload-icon {
	width: 64px;
	height: 64px;
	color: var(--primary-green);
	margin: 0 auto 1.5rem;
	filter: drop-shadow(0 0 20px rgba(16, 185, 129, 0.3));
}

.dropzone-title {
	font-size: 1.25rem;
	font-weight: 600;
	color: var(--text-primary);
	margin-bottom: 0.5rem;
}

.dropzone-text {
	font-size: 1rem;
	color: var(--text-secondary);
	margin-bottom: 0.25rem;
}

.dropzone-hint {
	font-size: 0.875rem;
	color: var(--text-muted);
}

.uploading-content {
	pointer-events: none;
}

.spinner {
	width: 48px;
	height: 48px;
	margin: 0 auto 1rem;
	border: 4px solid var(--border-color);
	border-top-color: var(--primary-green);
	border-radius: 50%;
	animation: spin 0.8s linear infinite;
}

.uploading-text {
	font-size: 1rem;
	color: var(--text-secondary);
}

.files-selected {
	margin-top: 2rem;
	padding: 1.5rem;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 12px;
}

.files-header {
	display: flex;
	justify-content: space-between;
	align-items: center;
	margin-bottom: 1rem;
	padding-bottom: 1rem;
	border-bottom: 1px solid var(--border-color);
}

.files-title {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	font-size: 1rem;
	font-weight: 600;
	color: var(--text-primary);
	margin: 0;
}

.files-icon {
	width: 20px;
	height: 20px;
	color: var(--primary-green);
}

.btn-clear {
	padding: 0.5rem 1rem;
	background: transparent;
	border: 1px solid var(--border-color);
	border-radius: 6px;
	color: var(--text-muted);
	font-size: 0.875rem;
	cursor: pointer;
	transition: all 0.3s ease;
}

.btn-clear:hover {
	border-color: var(--error);
	color: var(--error);
	background: rgba(239, 68, 68, 0.1);
}

.file-items {
	display: flex;
	flex-direction: column;
	gap: 0.5rem;
	margin-bottom: 1rem;
}

.file-item {
	display: flex;
	align-items: center;
	gap: 0.75rem;
	padding: 0.75rem;
	background: var(--bg-primary);
	border-radius: 8px;
	transition: all 0.3s ease;
}

.file-item:hover {
	background: var(--bg-tertiary);
}

.file-item-icon {
	width: 32px;
	height: 32px;
	color: var(--primary-green);
	flex-shrink: 0;
}

.file-item-info {
	flex: 1;
	display: flex;
	flex-direction: column;
	gap: 0.25rem;
}

.file-item-name {
	font-weight: 500;
	color: var(--text-primary);
	font-size: 0.875rem;
}

.file-item-size {
	font-size: 0.75rem;
	color: var(--text-muted);
}

.btn-remove {
	width: 32px;
	height: 32px;
	padding: 0.5rem;
	background: transparent;
	border: none;
	color: var(--text-muted);
	cursor: pointer;
	border-radius: 6px;
	transition: all 0.3s ease;
}

.btn-remove:hover {
	background: rgba(239, 68, 68, 0.1);
	color: var(--error);
}

.btn-remove svg {
	width: 100%;
	height: 100%;
}

.btn-upload {
	width: 100%;
	display: flex;
	align-items: center;
	justify-content: center;
	gap: 0.5rem;
	padding: 0.875rem 1.5rem;
	background: var(--primary-green);
	color: white;
	border: none;
	border-radius: 8px;
	font-size: 1rem;
	font-weight: 600;
	cursor: pointer;
	transition: all 0.3s ease;
}

.btn-upload:hover {
	background: var(--primary-dark);
	transform: translateY(-2px);
	box-shadow: 0 8px 20px rgba(16, 185, 129, 0.4);
}

.btn-upload:disabled {
	cursor: not-allowed;
	opacity: 0.7;
	transform: none;
}

.btn-icon {
	width: 20px;
	height: 20px;
}

.upload-progress {
	margin-top: 2rem;
	padding: 1.5rem;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 12px;
}

.progress-item {
	margin-bottom: 1rem;
}

.progress-item:last-child {
	margin-bottom: 0;
}

.progress-info {
	display: flex;
	justify-content: space-between;
	align-items: center;
	margin-bottom: 0.5rem;
}

.progress-name {
	font-size: 0.875rem;
	color: var(--text-secondary);
	font-weight: 500;
}

.progress-percent {
	font-size: 0.875rem;
	color: var(--primary-green);
	font-weight: 600;
}

.progress-bar {
	height: 6px;
	background: var(--bg-tertiary);
	border-radius: 3px;
	overflow: hidden;
}

.progress-fill {
	height: 100%;
	background: var(--primary-green);
	border-radius: 3px;
	transition: width 0.3s ease;
}

.progress-fill.error {
	background: var(--error);
}

@media (max-width: 768px) {
	.dropzone {
		padding: 2rem 1rem;
	}

	.upload-icon {
		width: 48px;
		height: 48px;
	}

	.files-header {
		flex-direction: column;
		gap: 0.75rem;
		align-items: flex-start;
	}

	.btn-clear {
		width: 100%;
	}
}
</style>
