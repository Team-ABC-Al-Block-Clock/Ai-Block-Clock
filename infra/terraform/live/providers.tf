provider "aws" {
  region = "ap-northeast-2"

  default_tags {
    tags = {
      Project   = "aiblockclock"
      ManagedBy = "terraform"
      Stack     = "live"
    }
  }
}
