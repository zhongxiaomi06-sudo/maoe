// Only this host-owned table knows the installed adapters. No project or model
// supplied module name, executable, policy or evidence is ever imported.
import {adapter as douyin} from '../adapters/douyin/acceptance.mjs'

const adapters = Object.freeze([douyin])
export const adapterFor = id => adapters.find(service => service.matches(id)) ?? null
