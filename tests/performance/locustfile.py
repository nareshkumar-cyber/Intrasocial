import os
from locust import HttpUser, between, task


class IntraSocialUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        self.token = os.getenv("LOCUST_AUTH_TOKEN", "")
        self.org_id = os.getenv("LOCUST_ORG_ID", "")
        self.headers = {}
        if self.token:
            self.headers["Authorization"] = f"Bearer {self.token}"
        if self.org_id:
            self.headers["X-Organization-Id"] = self.org_id

    @task(3)
    def health_check(self):
        self.client.get("/health")

    @task(4)
    def load_feed(self):
        if self.token and self.org_id:
            self.client.get("/api/v1/social/feed?feed_type=latest", headers=self.headers)

    @task(2)
    def search_posts(self):
        if self.token and self.org_id:
            self.client.get("/api/v1/search?q=workshop", headers=self.headers)

    @task(1)
    def query_rag(self):
        if self.token and self.org_id:
            self.client.post(
                "/api/v1/ai/assistant/ask",
                headers=self.headers,
                json={"question": "Summarize recent announcements"},
            )
