import { computed, reactive, ref } from 'vue'

export function useImagePreviewTransform() {
  const PREVIEW_IMAGE_MAX_SCALE = 8
  const previewImageScale = ref(1)
  // Offsets are fractions of the scaled media. At ±0.5 its edge reaches
  // the viewport centre, even if the window or the loaded image changes size.
  const previewOffset = reactive({ x: 0, y: 0 })
  const previewDrag = ref(null)
  const rotation = ref(0)
  const previewImageTransformStyle = computed(() => {
    // Translate in the rotated image's local axes so dragging stays screen-relative.
    const { x, y } = previewOffset
    const [tx, ty] = [[x, y], [y, -x], [-x, -y], [-y, x]][rotation.value / 90]
    const rotate = rotation.value ? `rotate(${rotation.value}deg) ` : ''
    return {
      transform: `${rotate}scale(${previewImageScale.value}) translate(${tx * 100}%, ${ty * 100}%)`,
      transformOrigin: 'center center',
      touchAction: 'none',
      cursor: previewImageScale.value <= 1 ? 'default' : previewDrag.value ? 'grabbing' : 'grab'
    }
  })

  const startPreviewDrag = (event) => {
    if (previewImageScale.value <= 1 || event.button !== 0 || previewDrag.value) return
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    previewDrag.value = { id: event.pointerId, x: event.clientX, y: event.clientY }
  }

  const movePreviewDrag = (event) => {
    const drag = previewDrag.value
    if (!drag || drag.id !== event.pointerId) return
    const { width, height } = event.currentTarget.getBoundingClientRect()
    if (!width || !height) return
    const clamp = n => Math.max(-0.5, Math.min(0.5, n))
    previewOffset.x = clamp(previewOffset.x + (event.clientX - drag.x) / width)
    previewOffset.y = clamp(previewOffset.y + (event.clientY - drag.y) / height)
    drag.x = event.clientX
    drag.y = event.clientY
  }

  const endPreviewDrag = (event) => {
    if (previewDrag.value?.id === event.pointerId) previewDrag.value = null
  }

  const centerPreviewImage = () => {
    previewDrag.value = null
    previewOffset.x = 0
    previewOffset.y = 0
  }

  const resetPreviewImageTransform = () => {
    rotation.value = 0
    previewImageScale.value = 1
    centerPreviewImage()
  }

  const maxScaleFor = (viewer) => {
    const media = viewer.querySelector('img, video')
    if (!media) return PREVIEW_IMAGE_MAX_SCALE
    // Use untransformed dimensions so the ceiling doesn't grow on each tick.
    const { offsetWidth: w, offsetHeight: h } = media
    if (!w || !h) return PREVIEW_IMAGE_MAX_SCALE
    const sideways = rotation.value % 180 !== 0
    const [width, height] = sideways ? [h, w] : [w, h]
    // A full-page screenshot or panorama can be only a few pixels wide/tall
    // at fit-to-view. Allow the same 8x detail zoom after fitting its short side.
    if (height >= width * 3) return PREVIEW_IMAGE_MAX_SCALE * Math.max(1, viewer.clientWidth / width)
    if (width >= height * 3) return PREVIEW_IMAGE_MAX_SCALE * Math.max(1, viewer.clientHeight / height)
    return PREVIEW_IMAGE_MAX_SCALE
  }

  const onPreviewImageWheel = (e) => {
    if (!e.deltaY) return
    const scale = previewImageScale.value * (e.deltaY < 0 ? 1.12 : 0.89)
    previewImageScale.value = Math.max(1, Math.min(maxScaleFor(e.currentTarget), scale))
    if (previewImageScale.value <= 1) centerPreviewImage()
  }

  const rotate = degrees => {
    centerPreviewImage()
    rotation.value = (rotation.value + degrees + 360) % 360
  }

  return {
    previewImageTransformStyle, resetPreviewImageTransform, onPreviewImageWheel,
    startPreviewDrag, movePreviewDrag, endPreviewDrag,
    rotatePreviewImageLeft: () => rotate(-90),
    rotatePreviewImageRight: () => rotate(90),
  }
}
