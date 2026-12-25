/**
 * Pure-JS zero-network QR Code encoder (ISO/IEC 18004, Byte mode, EC Level M, Versions 1-10).
 * Keeps TOTP otpauth:// secrets strictly local — never calls an external QR API.
 */

const GF_EXP = new Uint8Array(512)
const GF_LOG = new Uint8Array(256)
{
  let x = 1
  for (let i = 0; i < 255; i += 1) {
    GF_EXP[i] = x
    GF_LOG[x] = i
    x <<= 1
    if (x & 0x100) x ^= 0x11d
  }
  for (let i = 255; i < 512; i += 1) GF_EXP[i] = GF_EXP[i - 255]
}

const gfMul = (a, b) => (a === 0 || b === 0 ? 0 : GF_EXP[GF_LOG[a] + GF_LOG[b]])

const rsGeneratorPoly = (degree) => {
  let poly = [1]
  for (let i = 0; i < degree; i += 1) {
    const next = new Array(poly.length + 1).fill(0)
    const factor = GF_EXP[i]
    for (let j = 0; j < poly.length; j += 1) {
      next[j] ^= poly[j]
      next[j + 1] ^= gfMul(poly[j], factor)
    }
    poly = next
  }
  return poly
}

const rsComputeRemainder = (data, ecLen) => {
  const gen = rsGeneratorPoly(ecLen)
  const rem = new Uint8Array(ecLen)
  for (let i = 0; i < data.length; i += 1) {
    const factor = data[i] ^ rem[0]
    for (let j = 0; j < ecLen - 1; j += 1) rem[j] = rem[j + 1]
    rem[ecLen - 1] = 0
    if (factor !== 0) {
      for (let j = 0; j < ecLen; j += 1) rem[j] ^= gfMul(gen[j + 1], factor)
    }
  }
  return rem
}

// Level M version table: [version, totalCodewords, ecPerBlock, g1Blocks, g1Data, g2Blocks, g2Data, alignCoords]
const VERSION_TABLE_M = [
  [1, 26, 10, 1, 16, 0, 0, []],
  [2, 44, 16, 1, 28, 0, 0, [6, 18]],
  [3, 70, 26, 1, 44, 0, 0, [6, 22]],
  [4, 100, 18, 2, 32, 0, 0, [6, 26]],
  [5, 134, 24, 2, 43, 0, 0, [6, 30]],
  [6, 172, 16, 4, 27, 0, 0, [6, 34]],
  [7, 196, 18, 4, 31, 0, 0, [6, 22, 38]],
  [8, 242, 22, 2, 38, 2, 39, [6, 24, 42]],
  [9, 292, 22, 3, 36, 2, 37, [6, 26, 46]],
  [10, 346, 26, 4, 43, 1, 44, [6, 28, 50]],
  [11, 404, 30, 1, 50, 4, 51, [6, 30, 54]],
  [12, 466, 22, 6, 36, 2, 37, [6, 32, 58]],
]

const selectVersion = (byteLen) => {
  for (const entry of VERSION_TABLE_M) {
    const [ver, , , g1b, g1d, g2b, g2d] = entry
    const totalData = g1b * g1d + g2b * g2d
    const countBits = ver <= 9 ? 8 : 16
    const capacityBytes = Math.floor((totalData * 8 - 4 - countBits) / 8)
    if (byteLen <= capacityBytes) return entry
  }
  throw new Error('QR payload exceeds supported length')
}

const buildCodewords = (bytes, entry) => {
  const [ver, , ecPerBlock, g1b, g1d, g2b, g2d] = entry
  const totalData = g1b * g1d + g2b * g2d
  const bits = []
  const pushBits = (val, len) => {
    for (let i = len - 1; i >= 0; i -= 1) bits.push((val >>> i) & 1)
  }
  pushBits(0b0100, 4) // Byte mode
  pushBits(bytes.length, ver <= 9 ? 8 : 16)
  for (const b of bytes) pushBits(b, 8)
  const capBits = totalData * 8
  pushBits(0, Math.min(4, capBits - bits.length))
  while (bits.length % 8 !== 0) bits.push(0)
  const padBytes = [0xec, 0x11]
  let padIdx = 0
  while (bits.length < capBits) {
    pushBits(padBytes[padIdx % 2], 8)
    padIdx += 1
  }
  const data = new Uint8Array(totalData)
  for (let i = 0; i < totalData; i += 1) {
    let v = 0
    for (let b = 0; b < 8; b += 1) v = (v << 1) | bits[i * 8 + b]
    data[i] = v
  }

  const blocks = []
  const ecs = []
  let offset = 0
  for (let i = 0; i < g1b; i += 1) {
    const slice = data.subarray(offset, offset + g1d)
    blocks.push(slice)
    ecs.push(rsComputeRemainder(slice, ecPerBlock))
    offset += g1d
  }
  for (let i = 0; i < g2b; i += 1) {
    const slice = data.subarray(offset, offset + g2d)
    blocks.push(slice)
    ecs.push(rsComputeRemainder(slice, ecPerBlock))
    offset += g2d
  }

  const out = []
  const maxDataLen = Math.max(g1d, g2d)
  for (let i = 0; i < maxDataLen; i += 1) {
    for (const blk of blocks) {
      if (i < blk.length) out.push(blk[i])
    }
  }
  for (let i = 0; i < ecPerBlock; i += 1) {
    for (const ec of ecs) out.push(ec[i])
  }
  return out
}

const formatBitsForMask = (mask) => {
  // EC level M = 00
  const data = (0b00 << 3) | mask
  let rem = data
  for (let i = 0; i < 10; i += 1) rem = (rem << 1) ^ ((rem >>> 9) * 0x537)
  return ((data << 10) | rem) ^ 0x5412
}

const versionBitsFor = (ver) => {
  let rem = ver
  for (let i = 0; i < 12; i += 1) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25)
  return (ver << 12) | rem
}

export const encodeQrMatrix = (text) => {
  const bytes = new TextEncoder().encode(String(text || ''))
  const entry = selectVersion(bytes.length)
  const [ver, , , , , , , alignCoords] = entry
  const size = ver * 4 + 17
  const modules = Array.from({ length: size }, () => new Uint8Array(size))
  const isFunc = Array.from({ length: size }, () => new Uint8Array(size))

  const setFunc = (r, c, val) => {
    if (r < 0 || r >= size || c < 0 || c >= size) return
    modules[r][c] = val ? 1 : 0
    isFunc[r][c] = 1
  }

  const drawFinder = (r0, c0) => {
    for (let dr = -1; dr <= 7; dr += 1) {
      for (let dc = -1; dc <= 7; dc += 1) {
        const dist = Math.max(Math.abs(dr - 3), Math.abs(dc - 3))
        setFunc(r0 + dr, c0 + dc, dist !== 2 && dist !== 4)
      }
    }
  }
  drawFinder(0, 0)
  drawFinder(0, size - 7)
  drawFinder(size - 7, 0)

  for (let i = 0; i < size; i += 1) {
    if (!isFunc[6][i]) setFunc(6, i, i % 2 === 0)
    if (!isFunc[i][6]) setFunc(i, 6, i % 2 === 0)
  }

  for (const r of alignCoords) {
    for (const c of alignCoords) {
      if (isFunc[r][c]) continue
      for (let dr = -2; dr <= 2; dr += 1) {
        for (let dc = -2; dc <= 2; dc += 1) {
          setFunc(r + dr, c + dc, Math.max(Math.abs(dr), Math.abs(dc)) !== 1)
        }
      }
    }
  }

  // Reserve format info areas + dark module
  for (let i = 0; i <= 8; i += 1) {
    if (!isFunc[8][i]) setFunc(8, i, 0)
    if (!isFunc[i][8]) setFunc(i, 8, 0)
  }
  for (let i = size - 8; i < size; i += 1) {
    setFunc(8, i, 0)
    setFunc(i, 8, 0)
  }
  setFunc(size - 8, 8, 1)

  if (ver >= 7) {
    const vbits = versionBitsFor(ver)
    for (let i = 0; i < 18; i += 1) {
      const bit = (vbits >>> i) & 1
      const a = size - 11 + (i % 3)
      const b = Math.floor(i / 3)
      setFunc(a, b, bit)
      setFunc(b, a, bit)
    }
  }

  // Place data codewords in zigzag pattern
  const codewords = buildCodewords(bytes, entry)
  let bitIdx = 0
  const totalBits = codewords.length * 8
  for (let right = size - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5
    const upward = ((right + 1) & 2) === 0
    for (let vert = 0; vert < size; vert += 1) {
      const r = upward ? size - 1 - vert : vert
      for (let j = 0; j < 2; j += 1) {
        const c = right - j
        if (isFunc[r][c]) continue
        let dark = 0
        if (bitIdx < totalBits) {
          dark = (codewords[bitIdx >>> 3] >>> (7 - (bitIdx & 7))) & 1
          bitIdx += 1
        }
        // Apply mask 0: (r + c) % 2 === 0
        modules[r][c] = dark ^ ((r + c) % 2 === 0 ? 1 : 0)
      }
    }
  }

  // Write format bits for mask 0
  const fbits = formatBitsForMask(0)
  for (let i = 0; i <= 5; i += 1) setFunc(8, i, (fbits >>> i) & 1)
  setFunc(8, 7, (fbits >>> 6) & 1)
  setFunc(8, 8, (fbits >>> 7) & 1)
  setFunc(7, 8, (fbits >>> 8) & 1)
  for (let i = 9; i < 15; i += 1) setFunc(14 - i, 8, (fbits >>> i) & 1)
  for (let i = 0; i < 8; i += 1) setFunc(size - 1 - i, 8, (fbits >>> i) & 1)
  for (let i = 8; i < 15; i += 1) setFunc(8, size - 15 + i, (fbits >>> i) & 1)

  return modules
}

export const buildQrSvgPath = (text, quietZone = 4) => {
  const matrix = encodeQrMatrix(text)
  const n = matrix.length
  const total = n + quietZone * 2
  const parts = []
  for (let r = 0; r < n; r += 1) {
    for (let c = 0; c < n; c += 1) {
      if (matrix[r][c]) {
        parts.push(`M${c + quietZone},${r + quietZone}h1v1h-1z`)
      }
    }
  }
  return { viewBox: `0 0 ${total} ${total}`, path: parts.join(''), size: n }
}
