"""Demo wedding: synthetic generator output dressed with Indian family names."""
import random

from seatsmith.gen import make_event

SURNAMES = ("Sharma Iyer Reddy Patel Nair Gupta Menon Singh Kapoor Joshi Mehta Rao Bose Chopra Desai Pillai Verma Agarwal "
            "Banerjee Khanna Malhotra Naidu Shetty Kulkarni Bhatt Sinha Chatterjee Saxena Trivedi Hegde Jain Mishra "
            "Thakur Gowda Varma Kurup Pandey Dutta Sethi Bhatia Ahuja Bajaj Goel Kohli Tandon Arora Vyas Rastogi "
            "Mukherjee Srinivasan Subramaniam Venkatesh Krishnan Raman Balakrishnan Chandra Das Ghosh Sen Roy Lal Dixit").split()
FIRST = ("Aarav Vihaan Arjun Rohan Karan Ishaan Kabir Rahul Amit Vikram Suresh Ramesh Anil Sanjay Ravi Deepak Nikhil Siddharth "
         "Priya Ananya Diya Kavya Meera Neha Pooja Riya Sneha Divya Lakshmi Anjali Shruti Aditi Isha Nisha Radha Sita Tara Uma").split()


def build(n=300, seed=None):
    rng = random.Random(seed)
    d = make_event(n, max(5, n // 10), seed=rng.randrange(10**6))
    fams = sorted({g["group"] for g in d["guests"]}, key=lambda f: int(f[1:]))
    pool = SURNAMES[:]
    rng.shuffle(pool)
    label = {f: pool[i] if i < len(pool) else f"{pool[i % len(pool)]} {i // len(pool) + 1}" for i, f in enumerate(fams)}
    used = {}
    for g in d["guests"]:
        fam = label[g["group"]]
        taken = used.setdefault(fam, set())  # no two relatives share a first name
        first = rng.choice([f for f in FIRST if f not in taken] or FIRST)
        taken.add(first)
        g["name"], g["group"] = f"{first} {fam.split()[0]}", f"{fam} family"
    for tb in d["tables"][: max(1, len(d["tables"]) // 10)]:
        tb["warm"] = True  # the first tables sit by the heater
    return d
