from guardrail import new_facts

RESUME = "Built a Java microservice. Terraform, GitLab CI/CD, AWS. Synced data for nearly 100 customers."
JOB = "Go, Kubernetes, Kafka, gRPC, GCP. Distributed systems."
ORIG = "Built a Java microservice that synced data for nearly 100 customers."


def test_rejects_new_skill_with_capitals():
    assert new_facts(ORIG, "Built a Go microservice using gRPC for nearly 100 customers.", RESUME, JOB)


def test_rejects_changed_number():
    assert new_facts(ORIG, "Built a Java microservice that synced data for 150 customers.", RESUME, JOB)


def test_allows_honest_rewording():
    assert not new_facts(ORIG, "Engineered a Java microservice syncing data for nearly 100 customers.", RESUME, JOB)

def test_rejects_lowercase_job_skill():
        assert new_facts(ORIG, "Built a Java microservice on kubernetes for nearly 100 customers.",
                         RESUME, JOB, use_job_words=True)


def test_rejects_plural_variant_of_job_term():
    job = "Participate in on-call and lead postmortems."
    assert new_facts(ORIG, "Built a Java microservice and ran postmortem reviews for nearly 100 customers.",
                     RESUME, job, use_job_words=True)