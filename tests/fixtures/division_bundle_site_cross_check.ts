/**
 * Vettore di prova comune T-030/T-031 (RFC-010): verifica lato sito di un
 * bundle esportato e firmato da Ryzhuk OS. Nessuna chiave privata reale:
 * il bundle e la chiave pubblica sono passati come argomenti da un test
 * Python che li ha appena generati con una coppia di prova usa e getta.
 *
 * Uso:
 *   pnpm --filter api exec tsx <questo file> <bundle.json> <public_key.pem>
 *
 * Esegue dal repository del sito, importando le sue stesse funzioni
 * (canonical.ts / hash.ts / verify-signature.ts) cosi' la verifica e'
 * davvero quella del sito, non una sua reimplementazione.
 */
import { readFileSync } from "node:fs";
import { computeContentHash } from "../../../www.Ryzhuk Ai.net/ryzhukai_github/ryzhukai.net/apps/api/src/lib/division-bundle/hash.js";
import { verifyContentHashSignature } from "../../../www.Ryzhuk Ai.net/ryzhukai_github/ryzhukai.net/apps/api/src/lib/division-bundle/verify-signature.js";

const [, , bundlePath, publicKeyPath] = process.argv;
if (!bundlePath || !publicKeyPath) {
  console.error("uso: <bundle.json> <public_key.pem>");
  process.exit(2);
}

const bundle = JSON.parse(readFileSync(bundlePath, "utf-8"));
const publicKeyPem = readFileSync(publicKeyPath, "utf-8");

const recomputedHash = computeContentHash(bundle);
const hashMatches = recomputedHash === bundle.content_hash;
const signatureValid = verifyContentHashSignature(bundle.content_hash, bundle.signature, publicKeyPem);

console.log(JSON.stringify({ hashMatches, signatureValid, recomputedHash }));
process.exit(hashMatches && signatureValid ? 0 : 1);
