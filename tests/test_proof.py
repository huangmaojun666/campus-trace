import unittest
from copy import deepcopy
from hashlib import sha256

from backend.proof import root, generate_proof, verify_proof
from tests.registry_sample import vector


class Merkle(unittest.TestCase):
    def test_fixed_vector(self):
        data = vector()
        self.assertEqual(data["id_bytes32"], "3eb1bd439947eb762998e566ccc2e099c791118b2f40579cc4f7da2b5061b7f9")
        self.assertEqual(data["file_hash"], "856230c8f65efeed8173bba168c971198b6e80754708d819eec8f2e7f2f95ab8")
        self.assertEqual(data["meta_hash"], "0876e3e6b635567c7f07656a80eb09ce90fb10b8a2e370c3f1197910bb6d9c48")
        self.assertEqual(data["merkle"], "bb251da9b80bdf62b75a1116bddfd5cc9435ac0ae7f7025f4efa7023209c9139")
        for p in data["proofs"]:
            self.assertTrue(verify_proof(p["text"], p["path"], data["merkle"], chunk=p["chunk"], count=3))
        third = data["proofs"][2]
        self.assertEqual(third["path"][0], {"side": "right", "hash": third["leaf"]})

    def test_sizes_and_positions(self):
        for n in (1, 2, 3, 4, 5, 7, 8, 9, 31, 32, 33):
            chunks = [f"第{i}段" for i in range(n)]
            for i, text in enumerate(chunks, 1):
                path = generate_proof(chunks, i)
                self.assertTrue(verify_proof(text, path, root(chunks), chunk=i, count=n))
                self.assertFalse(verify_proof(text+"改", path, root(chunks), chunk=i, count=n))
        self.assertEqual(root(["A"]), sha256(bytes([0])+b"A").hexdigest())

    def test_invalid_inputs(self):
        for i in (0, -1, 2):
            with self.assertRaises(ValueError):
                generate_proof(["a"], i)
        with self.assertRaises(ValueError):
            root([])
        chunks = ["A", "B", "C"]
        path = generate_proof(chunks, 2)
        for update in ({"side": "right"}, {"hash": "ab"*32}, {"hash": "xyz"}, {"hash": None}):
            bad = deepcopy(path)
            bad[0].update(update)
            self.assertFalse(verify_proof("B", bad, root(chunks), chunk=2, count=3))
        for bad in ([], path[:-1], path+path, [None, None]):
            self.assertFalse(verify_proof("B", bad, root(chunks), chunk=2, count=3))
        self.assertFalse(verify_proof("B", path, root(chunks), chunk=1, count=3))
