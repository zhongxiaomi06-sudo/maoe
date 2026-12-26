// Grant only audited transports. CLI 2.11.0 pre-uploads ACP images to the
// provider's files API before the model turn. There is no upload grant.
export const supportedKimiCli = version => version === '2.8.1' || version === '2.11.0'
export const inlineKimiImages = version => version === '2.8.1'
